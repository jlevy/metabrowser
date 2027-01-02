// Shared Canvas2D drawing primitives, exact Björn Ottosson OKLCH color math,
// WCAG 2.1 contrast helpers, live Metabrowser theme bridge, and anchored tooltip helper.
// Adapted from vizz/typescript/src/viz_canvas.js for strict ES-module checkJs compliance.

import { resolveDistributionColorEntry } from "./code-analysis-model.js";

const DEFAULT_FALLBACK_COLOR = "#64748b";
const DEFAULT_DARK_INK = "#0f172a";
const DEFAULT_LIGHT_INK = "#ffffff";

const RE_HEX_STRICT = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/;
const RE_OKLCH_PARSE =
  /^oklch\(\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?)\s+([-+]?(?:\d+\.?\d*|\.\d+))(%?)\s+([-+]?(?:\d+\.?\d*|\.\d+))(deg|rad|grad|turn)?(?:\s*\/\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?))?\s*\)$/i;
const RE_RGB_PARSE =
  /^rgba?\(\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?)\s*[,\s]\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?)\s*[,\s]\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?)(?:\s*[,/]\s*([-+]?(?:\d+\.?\d*|\.\d+))(%?))?\s*\)$/i;
const NUM_PCT = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)%?";
const HUE_TOK = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:deg|rad|grad|turn)?";
const RE_HSL_COMMA = new RegExp(
  `^hsla?\\(\\s*${HUE_TOK}\\s*,\\s*${NUM_PCT}\\s*,\\s*${NUM_PCT}(?:\\s*,\\s*${NUM_PCT})?\\s*\\)$`,
  "i",
);
const RE_HSL_SPACE = new RegExp(
  `^hsla?\\(\\s*${HUE_TOK}\\s+${NUM_PCT}\\s+${NUM_PCT}(?:\\s*\\/\\s*${NUM_PCT})?\\s*\\)$`,
  "i",
);
const RE_CSS_VAR = /^var\(\s*--[a-zA-Z0-9_-]{1,48}\s*\)$/;
const SAFE_NAMED_COLORS = new Set([
  "currentcolor",
  "transparent",
  "inherit",
  "black",
  "white",
  "gray",
  "grey",
  "silver",
  "red",
  "maroon",
  "orange",
  "yellow",
  "olive",
  "lime",
  "green",
  "aqua",
  "teal",
  "blue",
  "navy",
  "fuchsia",
  "purple",
]);

/**
 * @typedef {Readonly<{
 *   isDark: boolean,
 *   fontSans: string,
 *   fontMono: string,
 *   weightNormal: number,
 *   weightMedium: number,
 *   weightBold: number,
 *   weightMonoNormal: number,
 *   weightMonoBold: number,
 *   surface: string,
 *   surfaceRaised: string,
 *   bg: string,
 *   bgSubtle: string,
 *   hoverBg: string,
 *   border: string,
 *   borderStrong: string,
 *   borderSubtle: string,
 *   text: string,
 *   textMeta: string,
 *   textMuted: string,
 *   accent: string,
 *   accentSoft: string,
 *   statusError: string,
 *   statusWarn: string,
 *   statusOk: string,
 *   ageColors: Readonly<{
 *     live: string,
 *     hour: string,
 *     day: string,
 *     week: string,
 *     month: string,
 *     older: string,
 *     undated: string,
 *   }>,
 *   resolveFamilyHex: (rawKey: unknown, isDarkOverride?: boolean) => string,
 * }>} VizThemePalette
 */

/** @param {number} v @param {number} lo @param {number} hi */
export function clamp(v, lo, hi) {
  if (!Number.isFinite(v)) {
    return lo;
  }
  return v < lo ? lo : v > hi ? hi : v;
}

/** @param {number} v */
export function clamp01(v) {
  return clamp(v, 0, 1);
}

/** @param {number} b */
function byteToHex(b) {
  const n = Math.round(clamp(b, 0, 255));
  return n < 16 ? `0${n.toString(16)}` : n.toString(16);
}

/** @param {number} h */
function normalizeHue(h) {
  if (!Number.isFinite(h)) {
    return 0;
  }
  const mod = ((h % 360) + 360) % 360;
  return mod >= 360 ? 0 : mod;
}

/**
 * Parse `#rgb`, `#rgba`, `#rrggbb`, or `#rrggbbaa`.
 * @param {unknown} hex
 * @returns {{ r: number, g: number, b: number, a: number } | null}
 */
export function parseHex(hex) {
  if (typeof hex !== "string") {
    return null;
  }
  const s = hex.trim();
  if (!RE_HEX_STRICT.test(s)) {
    return null;
  }
  const body = s.slice(1);
  if (body.length === 3 || body.length === 4) {
    const r = Number.parseInt(body[0] + body[0], 16);
    const g = Number.parseInt(body[1] + body[1], 16);
    const b = Number.parseInt(body[2] + body[2], 16);
    const a = body.length === 4 ? Number.parseInt(body[3] + body[3], 16) / 255 : 1;
    return { r, g, b, a };
  }
  const r = Number.parseInt(body.slice(0, 2), 16);
  const g = Number.parseInt(body.slice(2, 4), 16);
  const b = Number.parseInt(body.slice(4, 6), 16);
  const a = body.length === 8 ? Number.parseInt(body.slice(6, 8), 16) / 255 : 1;
  return { r, g, b, a };
}

/** @param {number} c01 */
function srgbToLinear(c01) {
  const c = clamp01(c01);
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** @param {number} x */
function linearToSrgb(x) {
  const c = clamp01(x);
  return c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
}

/**
 * Convert sRGB `[0..255]` channels into perceptual OKLCH.
 * @param {number} r
 * @param {number} g
 * @param {number} b
 */
export function srgbToOklch(r, g, b) {
  const rl = srgbToLinear(clamp(r, 0, 255) / 255);
  const gl = srgbToLinear(clamp(g, 0, 255) / 255);
  const bl = srgbToLinear(clamp(b, 0, 255) / 255);

  const l = Math.cbrt(0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl);
  const m = Math.cbrt(0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl);
  const s = Math.cbrt(0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl);

  const L = clamp01(0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s);
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const bv = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;

  const rawC = Math.hypot(a, bv);
  if (rawC < 1e-7) {
    return { L, C: 0, h: 0 };
  }
  return { L, C: rawC, h: normalizeHue((Math.atan2(bv, a) * 180) / Math.PI) };
}

/** @param {number} L @param {number} C @param {number} hDeg */
function oklchToLinearSrgb(L, C, hDeg) {
  const hRad = (hDeg * Math.PI) / 180;
  const a = C * Math.cos(hRad);
  const bv = C * Math.sin(hRad);

  const l_ = L + 0.3963377774 * a + 0.2158037573 * bv;
  const m_ = L - 0.1055613458 * a - 0.0638541728 * bv;
  const s_ = L - 0.0894841775 * a - 1.291485548 * bv;

  const l = l_ * l_ * l_;
  const m = m_ * m_ * m_;
  const s = s_ * s_ * s_;

  return {
    r: 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    g: -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    b: -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  };
}

/** @param {{ r: number, g: number, b: number }} rgb */
function inLinearSrgbGamut(rgb) {
  const eps = 1e-6;
  return (
    rgb.r >= -eps &&
    rgb.r <= 1 + eps &&
    rgb.g >= -eps &&
    rgb.g <= 1 + eps &&
    rgb.b >= -eps &&
    rgb.b <= 1 + eps
  );
}

/** @param {string} baseHex @param {number | undefined} a */
function formatHexAlpha(baseHex, a) {
  if (a === undefined || !Number.isFinite(a)) {
    return baseHex;
  }
  const alphaByte = Math.round(clamp01(a) * 255);
  return alphaByte >= 255 ? baseHex : baseHex + byteToHex(alphaByte);
}

/** @param {number} a */
function formatAlpha(a) {
  const c = clamp01(a);
  if (c < 1e-6) {
    return "0";
  }
  if (c >= 1) {
    return "1";
  }
  return c.toFixed(6).replace(/\.?0+$/, "");
}

/**
 * Convert perceptual OKLCH into a chroma-bisected gamut-clamped `#rrggbb` string.
 * @param {number} L
 * @param {number} C
 * @param {number} h
 * @param {number} [a]
 */
export function oklchToHex(L, C, h, a) {
  const safeL = Number.isFinite(L) ? clamp01(L) : 0.5;
  const safeC = Number.isFinite(C) && C > 0 ? C : 0;
  const safeH = normalizeHue(h);

  if (safeL <= 0) {
    return formatHexAlpha("#000000", a);
  }
  if (safeL >= 1) {
    return formatHexAlpha("#ffffff", a);
  }

  const clampedC = Math.min(safeC, 0.5);
  let rgb = oklchToLinearSrgb(safeL, clampedC, safeH);
  if (clampedC > 0 && !inLinearSrgbGamut(rgb)) {
    let lo = 0;
    let hi = clampedC;
    let best = oklchToLinearSrgb(safeL, 0, safeH);
    for (let i = 0; i < 24; i += 1) {
      const mid = (lo + hi) * 0.5;
      const cand = oklchToLinearSrgb(safeL, mid, safeH);
      if (inLinearSrgbGamut(cand)) {
        lo = mid;
        best = cand;
      } else {
        hi = mid;
      }
    }
    rgb = best;
  }

  const r8 = Math.round(linearToSrgb(rgb.r) * 255);
  const g8 = Math.round(linearToSrgb(rgb.g) * 255);
  const b8 = Math.round(linearToSrgb(rgb.b) * 255);
  return formatHexAlpha(`#${byteToHex(r8)}${byteToHex(g8)}${byteToHex(b8)}`, a);
}

/**
 * Parse a CSS `oklch(...)` string into `#rrggbb` (or `#rrggbbaa`), or null.
 * @param {unknown} raw
 */
export function parseOklchCss(raw) {
  if (typeof raw !== "string") {
    return null;
  }
  const m = RE_OKLCH_PARSE.exec(raw.trim());
  if (!m) {
    return null;
  }
  const lRaw = Number.parseFloat(m[1]);
  const L = m[2] === "%" ? lRaw / 100 : lRaw;
  const cRaw = Number.parseFloat(m[3]);
  const C = m[4] === "%" ? (cRaw / 100) * 0.4 : cRaw;
  let h = Number.parseFloat(m[5]);
  const unit = (m[6] || "deg").toLowerCase();
  if (unit === "rad") {
    h = (h * 180) / Math.PI;
  } else if (unit === "grad") {
    h = h * 0.9;
  } else if (unit === "turn") {
    h = h * 360;
  }
  let alpha;
  if (m[7] !== undefined) {
    const aRaw = Number.parseFloat(m[7]);
    alpha = m[8] === "%" ? aRaw / 100 : aRaw;
  }
  return oklchToHex(L, C, h, alpha);
}

/**
 * Normalize CSS `#hex`, `oklch(...)`, or `rgb()/rgba()` into Canvas2D `#rrggbb`.
 * @param {unknown} raw
 * @param {string} [fallbackHex]
 */
export function normalizeCssColorToHex(raw, fallbackHex = DEFAULT_FALLBACK_COLOR) {
  const fb = parseHex(fallbackHex) ? fallbackHex.trim() : DEFAULT_FALLBACK_COLOR;
  if (typeof raw !== "string") {
    return fb;
  }
  const s = raw.trim();
  if (!s) {
    return fb;
  }
  const parsedHex = parseHex(s);
  if (parsedHex) {
    return formatHexAlpha(
      `#${byteToHex(parsedHex.r)}${byteToHex(parsedHex.g)}${byteToHex(parsedHex.b)}`,
      parsedHex.a < 1 ? parsedHex.a : undefined,
    );
  }
  const oklchHex = parseOklchCss(s);
  if (oklchHex) {
    return oklchHex;
  }
  const rgbMatch = RE_RGB_PARSE.exec(s);
  if (rgbMatch) {
    /** @param {string} val @param {string} pct */
    const ch = (val, pct) => {
      const n = Number.parseFloat(val);
      return pct === "%" ? (n / 100) * 255 : n;
    };
    const r = ch(rgbMatch[1], rgbMatch[2]);
    const g = ch(rgbMatch[3], rgbMatch[4]);
    const b = ch(rgbMatch[5], rgbMatch[6]);
    let alpha;
    if (rgbMatch[7] !== undefined) {
      const aRaw = Number.parseFloat(rgbMatch[7]);
      alpha = rgbMatch[8] === "%" ? aRaw / 100 : aRaw;
    }
    return formatHexAlpha(`#${byteToHex(r)}${byteToHex(g)}${byteToHex(b)}`, alpha);
  }
  return fb;
}

/**
 * Convert hex/oklch color plus alpha in `[0, 1]` to `rgba(r,g,b,a)`.
 * @param {string} color
 * @param {number} alpha
 */
export function hexWithAlpha(color, alpha) {
  const hex = parseHex(color) ? color : normalizeCssColorToHex(color, DEFAULT_FALLBACK_COLOR);
  const parsed = parseHex(hex);
  const safeA = Number.isFinite(alpha) ? clamp01(alpha) : 1;
  if (!parsed) {
    return `rgba(100,116,139,${formatAlpha(safeA)})`;
  }
  const outA = parsed.a < 1 ? clamp01(parsed.a * safeA) : safeA;
  return `rgba(${parsed.r},${parsed.g},${parsed.b},${formatAlpha(outA)})`;
}

/**
 * Identity-preserving OKLCH hover color (hue invariant across both themes).
 * @param {string} color
 * @param {boolean} isDark
 */
export function hoverColor(color, isDark) {
  const hex = parseHex(color) ? color : normalizeCssColorToHex(color, DEFAULT_FALLBACK_COLOR);
  const parsed = parseHex(hex);
  if (!parsed) {
    return isDark ? "#94a3b8" : "#475569";
  }
  const { L, C, h } = srgbToOklch(parsed.r, parsed.g, parsed.b);
  const nextL = isDark
    ? L > 0.88
      ? Math.max(0.74, L - 0.14)
      : clamp(L + 0.12, 0.28, 0.96)
    : L < 0.28
      ? clamp(L + 0.16, 0.28, 0.44)
      : clamp(L - 0.14, 0.14, 0.88);
  const nextC = Math.min(C * (isDark ? 1.15 : 1.18), 0.34);
  return oklchToHex(nextL, nextC, h, parsed.a < 1 ? parsed.a : undefined);
}

/** @param {string} hex */
export function relativeLuminance(hex) {
  const parsed = parseHex(hex);
  if (!parsed) {
    return 0;
  }
  const r = srgbToLinear(parsed.r / 255);
  const g = srgbToLinear(parsed.g / 255);
  const b = srgbToLinear(parsed.b / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** @param {string} hexA @param {string} hexB */
export function contrastRatio(hexA, hexB) {
  if (!parseHex(hexA) || !parseHex(hexB)) {
    return 1;
  }
  const lumA = relativeLuminance(hexA);
  const lumB = relativeLuminance(hexB);
  return (Math.max(lumA, lumB) + 0.05) / (Math.min(lumA, lumB) + 0.05);
}

/**
 * Pick higher-contrast ink against `bgHex`.
 * @param {string} bgHex
 * @param {string} [darkInk]
 * @param {string} [lightInk]
 */
export function pickReadableInk(bgHex, darkInk = DEFAULT_DARK_INK, lightInk = DEFAULT_LIGHT_INK) {
  const dark = parseHex(darkInk) ? darkInk.trim() : DEFAULT_DARK_INK;
  const light = parseHex(lightInk) ? lightInk.trim() : DEFAULT_LIGHT_INK;
  const normBg = parseHex(bgHex) ? bgHex : normalizeCssColorToHex(bgHex, "");
  if (!parseHex(normBg)) {
    return dark;
  }
  return contrastRatio(normBg, dark) >= contrastRatio(normBg, light) ? dark : light;
}

/** @param {unknown} raw */
export function escHtml(raw) {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** @param {unknown} s */
function isAllowedCssColor(s) {
  if (typeof s !== "string" || !s || s.length > 64 || /[;{}'"`\\<>]/.test(s)) {
    return false;
  }
  for (let i = 0; i < s.length; i += 1) {
    const code = s.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) {
      return false;
    }
  }
  if (SAFE_NAMED_COLORS.has(s.toLowerCase())) {
    return true;
  }
  return (
    RE_HEX_STRICT.test(s) ||
    RE_RGB_PARSE.test(s) ||
    RE_HSL_COMMA.test(s) ||
    RE_HSL_SPACE.test(s) ||
    RE_OKLCH_PARSE.test(s) ||
    RE_CSS_VAR.test(s)
  );
}

/**
 * Strict CSS color allowlist validator.
 * @param {unknown} raw
 * @param {string} [fallback]
 */
export function safeCssColor(raw, fallback = DEFAULT_FALLBACK_COLOR) {
  const fbCand = typeof fallback === "string" ? fallback.trim() : "";
  const fb = isAllowedCssColor(fbCand) ? fbCand : DEFAULT_FALLBACK_COLOR;
  if (typeof raw !== "string") {
    return fb;
  }
  const s = raw.trim();
  return isAllowedCssColor(s) ? s : fb;
}

/**
 * Size a Canvas2D backing store for HiDPI rendering with DPR clamped to `[1, 3]`.
 * @param {HTMLCanvasElement | null | undefined} canvas
 * @param {number} cssW
 * @param {number} cssH
 * @param {number} [dpr]
 */
export function setupHiDpiCanvas(canvas, cssW, cssH, dpr) {
  if (!canvas || typeof canvas.getContext !== "function") {
    return null;
  }
  if (!Number.isFinite(cssW) || !Number.isFinite(cssH) || cssW <= 0 || cssH <= 0) {
    return null;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return null;
  }
  const rawDpr =
    dpr !== undefined && Number.isFinite(dpr)
      ? dpr
      : typeof window !== "undefined" && Number.isFinite(window.devicePixelRatio)
        ? window.devicePixelRatio
        : 1;
  const clampedDpr = clamp(rawDpr, 1, 3);
  const physW = Math.max(1, Math.round(cssW * clampedDpr));
  const physH = Math.max(1, Math.round(cssH * clampedDpr));

  const resized = canvas.width !== physW || canvas.height !== physH;
  if (canvas.width !== physW) {
    canvas.width = physW;
  }
  if (canvas.height !== physH) {
    canvas.height = physH;
  }
  if (typeof ctx.setTransform === "function") {
    ctx.setTransform(clampedDpr, 0, 0, clampedDpr, 0, 0);
  } else if (typeof ctx.scale === "function" && resized) {
    ctx.scale(clampedDpr, clampedDpr);
  }
  return { ctx, dpr: clampedDpr, w: cssW, h: cssH, physW, physH, resized };
}

/** @param {string} s */
function codePointEnds(s) {
  const ends = [];
  for (let i = 0; i < s.length; ) {
    const cu = s.charCodeAt(i);
    if (cu >= 0xd800 && cu <= 0xdbff && i + 1 < s.length) {
      const next = s.charCodeAt(i + 1);
      if (next >= 0xdc00 && next <= 0xdfff) {
        i += 2;
        ends.push(i);
        continue;
      }
    }
    i += 1;
    ends.push(i);
  }
  return ends;
}

/**
 * Surrogate-pair-safe Canvas2D label truncation with ellipsis.
 * @param {CanvasRenderingContext2D | null | undefined} ctx
 * @param {unknown} text
 * @param {number} maxWidth
 */
export function truncateLabel(ctx, text, maxWidth) {
  if (text == null || !Number.isFinite(maxWidth) || maxWidth <= 0) {
    return "";
  }
  const s = String(text);
  if (!s) {
    return "";
  }
  if (!ctx || typeof ctx.measureText !== "function") {
    const estChars = Math.floor(maxWidth / 6.5);
    if (estChars <= 0) {
      return "";
    }
    const cpEnds = codePointEnds(s);
    if (cpEnds.length <= estChars) {
      return s;
    }
    return estChars <= 1 ? "" : `${s.slice(0, cpEnds[estChars - 2])}…`;
  }

  const fullW = ctx.measureText(s).width;
  if (!Number.isFinite(fullW)) {
    return "";
  }
  if (fullW <= maxWidth) {
    return s;
  }

  const ell = "…";
  const ellW = ctx.measureText(ell).width;
  if (!Number.isFinite(ellW) || ellW >= maxWidth) {
    return "";
  }

  const cpEnds = codePointEnds(s);
  const cpCount = cpEnds.length;
  if (cpCount <= 1) {
    return "";
  }

  /** @param {number} k */
  const fits = (k) => {
    if (k <= 0) {
      return true;
    }
    const w = ctx.measureText(`${s.slice(0, cpEnds[k - 1])}${ell}`).width;
    return Number.isFinite(w) && w <= maxWidth;
  };

  let lo = 0;
  let hi = cpCount - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (fits(mid)) {
      lo = mid;
    } else {
      hi = mid - 1;
    }
  }
  return lo > 0 ? `${s.slice(0, cpEnds[lo - 1])}${ell}` : "";
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} x
 * @param {number} y
 * @param {number} w
 * @param {number} h
 * @param {number} r
 */
function traceRoundedRect(ctx, x, y, w, h, r) {
  const rr = Math.max(0, Math.min(r, w * 0.5, h * 0.5));
  ctx.beginPath();
  if (rr <= 0) {
    ctx.rect(x, y, w, h);
    return;
  }
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

/**
 * @template T
 * @param {CanvasRenderingContext2D} ctx
 * @param {() => T} drawFn
 * @returns {T}
 */
function withSavedState(ctx, drawFn) {
  const hasSave = typeof ctx.save === "function" && typeof ctx.restore === "function";
  if (hasSave) {
    ctx.save();
  }
  try {
    return drawFn();
  } finally {
    if (hasSave) {
      ctx.restore();
    }
  }
}

/**
 * Draw a quadratic Bezier dependency/constellation arc with optional arrowhead.
 * @param {CanvasRenderingContext2D | null | undefined} ctx
 * @param {number} x0
 * @param {number} y0
 * @param {number} x1
 * @param {number} y1
 * @param {{
 *   curvature?: number,
 *   maxOffset?: number,
 *   alpha?: number,
 *   color?: string,
 *   strokeStyle?: string,
 *   lineWidth?: number,
 *   dash?: number[],
 *   arrow?: boolean | { size?: number, fill?: boolean },
 * }} [opts]
 */
export function drawGracefulArc(ctx, x0, y0, x1, y1, opts = {}) {
  if (
    !ctx ||
    !Number.isFinite(x0) ||
    !Number.isFinite(y0) ||
    !Number.isFinite(x1) ||
    !Number.isFinite(y1)
  ) {
    return false;
  }
  const dx = x1 - x0;
  const dy = y1 - y0;
  const dist = Math.hypot(dx, dy);
  if (!Number.isFinite(dist) || dist < 1e-4) {
    return false;
  }
  const curvature =
    opts.curvature !== undefined && Number.isFinite(opts.curvature) ? opts.curvature : 0.22;
  const maxOffset =
    opts.maxOffset !== undefined && Number.isFinite(opts.maxOffset) && opts.maxOffset >= 0
      ? opts.maxOffset
      : Number.POSITIVE_INFINITY;
  const alpha = opts.alpha !== undefined && Number.isFinite(opts.alpha) ? clamp01(opts.alpha) : 0.4;
  const strokeStyle = opts.strokeStyle || opts.color || DEFAULT_FALLBACK_COLOR;
  const lineWidth =
    opts.lineWidth !== undefined && Number.isFinite(opts.lineWidth) && opts.lineWidth > 0
      ? opts.lineWidth
      : 1.2;

  const rawOff = dist * curvature;
  const off = Math.sign(rawOff) * Math.min(Math.abs(rawOff), maxOffset);
  const cpx = (x0 + x1) * 0.5 + (-dy / dist) * off;
  const cpy = (y0 + y1) * 0.5 + (dx / dist) * off;

  return withSavedState(ctx, () => {
    const baseAlpha = Number.isFinite(ctx.globalAlpha) ? ctx.globalAlpha : 1;
    ctx.globalAlpha = baseAlpha * alpha;
    ctx.strokeStyle = strokeStyle;
    ctx.lineWidth = lineWidth;
    ctx.lineCap = "round";
    if (Array.isArray(opts.dash) && typeof ctx.setLineDash === "function") {
      ctx.setLineDash(opts.dash.filter((n) => Number.isFinite(n) && n >= 0));
    }
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.quadraticCurveTo(cpx, cpy, x1, y1);
    ctx.stroke();

    if (opts.arrow) {
      const cfg = typeof opts.arrow === "object" ? opts.arrow : {};
      const headLen =
        cfg.size !== undefined && Number.isFinite(cfg.size) && cfg.size > 0
          ? cfg.size
          : Math.max(5, Math.min(11, lineWidth * 3.5 + 3));
      const tx = x1 - cpx;
      const ty = y1 - cpy;
      const tLen = Math.hypot(tx, ty);
      if (tLen > 1e-4) {
        const ux = tx / tLen;
        const uy = ty / tLen;
        const cosA = 0.898794;
        const sinA = 0.438371;
        const ax = x1 - headLen * (ux * cosA - uy * sinA);
        const ay = y1 - headLen * (uy * cosA + ux * sinA);
        const bx = x1 - headLen * (ux * cosA + uy * sinA);
        const by = y1 - headLen * (uy * cosA - ux * sinA);
        if (typeof ctx.setLineDash === "function") {
          ctx.setLineDash([]);
        }
        ctx.beginPath();
        if (cfg.fill === false) {
          ctx.moveTo(ax, ay);
          ctx.lineTo(x1, y1);
          ctx.lineTo(bx, by);
          ctx.stroke();
        } else {
          ctx.moveTo(x1, y1);
          ctx.lineTo(ax, ay);
          ctx.lineTo(bx, by);
          ctx.closePath();
          ctx.fillStyle = strokeStyle;
          ctx.fill();
        }
      }
    }
    return { cpx, cpy };
  });
}

/**
 * Draw a rounded badge/pill with centered truncated label.
 * @param {CanvasRenderingContext2D | null | undefined} ctx
 * @param {number} x
 * @param {number} y
 * @param {number} w
 * @param {number} h
 * @param {{
 *   radius?: number,
 *   alpha?: number,
 *   fillStyle?: string,
 *   strokeStyle?: string,
 *   lineWidth?: number,
 *   label?: string,
 *   font?: string,
 *   textColor?: string,
 *   padX?: number,
 * }} [opts]
 */
export function drawPill(ctx, x, y, w, h, opts = {}) {
  if (
    !ctx ||
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    !Number.isFinite(w) ||
    !Number.isFinite(h) ||
    w <= 0 ||
    h <= 0
  ) {
    return false;
  }
  const radius =
    opts.radius !== undefined && Number.isFinite(opts.radius) && opts.radius >= 0
      ? opts.radius
      : h * 0.5;
  const alpha = opts.alpha !== undefined && Number.isFinite(opts.alpha) ? clamp01(opts.alpha) : 1;
  const fillStyle = opts.fillStyle ?? "#f8fafc";
  const strokeStyle = opts.strokeStyle ?? "#cbd5e1";
  const lineWidth =
    opts.lineWidth !== undefined && Number.isFinite(opts.lineWidth) && opts.lineWidth >= 0
      ? opts.lineWidth
      : 1;

  return withSavedState(ctx, () => {
    const baseAlpha = Number.isFinite(ctx.globalAlpha) ? ctx.globalAlpha : 1;
    ctx.globalAlpha = baseAlpha * alpha;
    traceRoundedRect(ctx, x, y, w, h, radius);
    if (fillStyle) {
      ctx.fillStyle = fillStyle;
      ctx.fill();
    }
    if (strokeStyle && lineWidth > 0) {
      ctx.strokeStyle = strokeStyle;
      ctx.lineWidth = lineWidth;
      ctx.stroke();
    }
    if (opts.label) {
      if (opts.font) {
        ctx.font = opts.font;
      }
      const padX =
        opts.padX !== undefined && Number.isFinite(opts.padX) && opts.padX >= 0
          ? opts.padX
          : Math.min(8, w * 0.2);
      const fitted = truncateLabel(ctx, opts.label, Math.max(0, w - padX * 2));
      if (fitted) {
        ctx.fillStyle =
          opts.textColor || (parseHex(fillStyle) ? pickReadableInk(fillStyle) : DEFAULT_DARK_INK);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(fitted, x + w * 0.5, y + h * 0.5);
      }
    }
    return true;
  });
}

/**
 * Draw a pixel-aligned 0px-corner architectural frame.
 * @param {CanvasRenderingContext2D | null | undefined} ctx
 * @param {number} x
 * @param {number} y
 * @param {number} w
 * @param {number} h
 * @param {{
 *   alpha?: number,
 *   fillStyle?: string,
 *   strokeStyle?: string,
 *   lineWidth?: number,
 *   dash?: number[],
 * }} [opts]
 */
export function drawCrispRect(ctx, x, y, w, h, opts = {}) {
  if (
    !ctx ||
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    !Number.isFinite(w) ||
    !Number.isFinite(h) ||
    w <= 0 ||
    h <= 0
  ) {
    return false;
  }
  const alpha = opts.alpha !== undefined && Number.isFinite(opts.alpha) ? clamp01(opts.alpha) : 1;
  const fillStyle = opts.fillStyle ?? "";
  const strokeStyle = opts.strokeStyle ?? "";
  const lineWidth =
    opts.lineWidth !== undefined && Number.isFinite(opts.lineWidth) && opts.lineWidth >= 0
      ? opts.lineWidth
      : 1;

  const rx = Math.round(x);
  const ry = Math.round(y);
  const rw = Math.max(w < 1 ? w : 1, Math.round(x + w) - rx);
  const rh = Math.max(h < 1 ? h : 1, Math.round(y + h) - ry);

  return withSavedState(ctx, () => {
    const baseAlpha = Number.isFinite(ctx.globalAlpha) ? ctx.globalAlpha : 1;
    ctx.globalAlpha = baseAlpha * alpha;
    if (fillStyle) {
      ctx.fillStyle = fillStyle;
      ctx.fillRect(rx, ry, rw, rh);
    }
    if (strokeStyle && lineWidth > 0) {
      const inset = lineWidth * 0.5;
      const sw = Math.max(0, rw - lineWidth);
      const sh = Math.max(0, rh - lineWidth);
      if (sw > 0 && sh > 0) {
        ctx.strokeStyle = strokeStyle;
        ctx.lineWidth = lineWidth;
        if (Array.isArray(opts.dash) && typeof ctx.setLineDash === "function") {
          ctx.setLineDash(opts.dash.filter((n) => Number.isFinite(n) && n >= 0));
        }
        ctx.strokeRect(rx + inset, ry + inset, sw, sh);
      } else {
        ctx.fillStyle = strokeStyle;
        ctx.fillRect(rx, ry, rw, rh);
      }
    }
    return { x: rx, y: ry, w: rw, h: rh };
  });
}

/**
 * Per-document theme palette cache keyed by active `data-theme` and SDK reference so
 * 60fps pointer hovers and playhead scrubs skip redundant `getComputedStyle` + OKLCH math.
 * @type {WeakMap<Document, { themeKey: string, mbRef: unknown, palette: VizThemePalette }>}
 */
const hostVizThemeCache = new WeakMap();

/**
 * Read live Metabrowser host OKLCH design tokens without mutating `doc`.
 * Converts every color token into Canvas2D-safe `#rrggbb` hex and exposes
 * `resolveFamilyHex` backed by `mb.fileTypes.distributionColor("family:<id>")`.
 *
 * @param {Document | null | undefined} doc
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @returns {VizThemePalette}
 */
export function readHostVizTheme(doc, mb) {
  const rootEl = doc?.documentElement ?? null;
  const rawThemeAttr =
    rootEl?.dataset?.theme ??
    (typeof rootEl?.getAttribute === "function" ? rootEl.getAttribute("data-theme") : null) ??
    "";
  const themeKey = rawThemeAttr === "dark" ? "dark" : "light";
  if (doc && typeof doc === "object") {
    const cached = hostVizThemeCache.get(doc);
    if (cached && cached.themeKey === themeKey && cached.mbRef === mb) {
      return cached.palette;
    }
  }
  const isDark = themeKey === "dark";

  const getCs =
    doc?.defaultView && typeof doc.defaultView.getComputedStyle === "function"
      ? (/** @type {Element} */ el) => doc.defaultView?.getComputedStyle(el) ?? null
      : typeof getComputedStyle === "function"
        ? getComputedStyle
        : null;

  /** @type {CSSStyleDeclaration | null} */
  let cs = null;
  if (rootEl && getCs) {
    try {
      cs = getCs(rootEl);
    } catch {
      cs = null;
    }
  }

  /** @param {string} prop @param {string} fallback */
  const readVar = (prop, fallback) => {
    const raw = cs?.getPropertyValue?.(prop);
    const trimmed = raw ? raw.trim() : "";
    return trimmed || fallback;
  };

  /** @param {string[]} props @param {string} fallbackHex */
  const colorAny = (props, fallbackHex) => {
    for (const prop of props) {
      const val = readVar(prop, "");
      if (val) {
        return normalizeCssColorToHex(val, fallbackHex);
      }
    }
    return fallbackHex;
  };

  /** @param {string} prop @param {number} fallback */
  const readWeight = (prop, fallback) => {
    const n = Math.round(Number.parseFloat(readVar(prop, "")));
    return Number.isFinite(n) && n >= 100 && n <= 900 ? n : fallback;
  };

  const neutralFallback = colorAny(
    ["--mb-distribution-other", "--muted"],
    isDark ? "#a4acb7" : "#6d767e",
  );

  /** @type {Map<string, string>} */
  const familyCache = new Map();
  /**
   * Resolve an official Metabrowser file-type family color for Canvas2D.
   * @param {unknown} rawKey
   * @param {boolean} [isDarkOverride]
   */
  function resolveFamilyHex(rawKey, isDarkOverride = isDark) {
    const cacheKey = `${isDarkOverride ? "d" : "l"}:${String(rawKey ?? "")}`;
    const hit = familyCache.get(cacheKey);
    if (hit) {
      return hit;
    }
    const entry = resolveDistributionColorEntry(mb, rawKey);
    const resolved = entry
      ? normalizeCssColorToHex(isDarkOverride ? entry.dark : entry.light, neutralFallback)
      : neutralFallback;
    familyCache.set(cacheKey, resolved);
    return resolved;
  }

  const palette = Object.freeze({
    isDark,
    fontSans: readVar(
      "--font-sans",
      '"Public Sans", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    ),
    fontMono: readVar(
      "--font-mono",
      '"Google Sans Code", ui-monospace, "SF Mono", Menlo, Consolas, monospace',
    ),
    weightNormal: readWeight("--weight-normal", 400),
    weightMedium: readWeight("--weight-medium", 550),
    weightBold: readWeight("--weight-bold", 700),
    weightMonoNormal: readWeight("--mb-mono-body-weight", 400),
    weightMonoBold: readWeight("--mb-mono-bold-weight", 580),
    surface: colorAny(["--viz-surface", "--bg"], isDark ? "#1f232d" : "#ffffff"),
    surfaceRaised: colorAny(
      ["--viz-surface-raised", "--sidebar-bg"],
      isDark ? "#1b1e27" : "#f8fafc",
    ),
    bg: colorAny(["--bg", "--viz-surface"], isDark ? "#15171e" : "#fafafa"),
    bgSubtle: colorAny(["--viz-surface-sunken", "--header-bg"], isDark ? "#1d2029" : "#f3f4f6"),
    hoverBg: colorAny(["--hover-bg", "--viz-surface-hover"], isDark ? "#2d3340" : "#f1f5f9"),
    border: colorAny(["--viz-border", "--border"], isDark ? "#373d48" : "#cbd5e1"),
    borderStrong: colorAny(["--viz-border-strong", "--border"], isDark ? "#49515f" : "#94a3b8"),
    borderSubtle: colorAny(["--viz-border-subtle", "--border"], isDark ? "#353b45" : "#e2e8f0"),
    text: colorAny(["--viz-text", "--text"], isDark ? "#e7ebef" : "#121212"),
    textMeta: colorAny(["--viz-text-meta", "--text"], isDark ? "#b9c0cb" : "#384252"),
    textMuted: colorAny(["--muted", "--viz-text-muted"], isDark ? "#a4acb7" : "#64748b"),
    accent: colorAny(["--link"], isDark ? "#68b5f8" : "#1474b8"),
    accentSoft: colorAny(["--highlight-bg"], isDark ? "#183356" : "#dcebfe"),
    statusError: colorAny(["--status-error-text"], isDark ? "#ff7064" : "#cc2929"),
    statusWarn: colorAny(["--status-warning-text"], isDark ? "#ff9858" : "#b35507"),
    statusOk: colorAny(["--status-success-text"], isDark ? "#67d28a" : "#15803d"),
    ageColors: Object.freeze({
      live: colorAny(["--file-age-live"], isDark ? "#fab558" : "#da8f0b"),
      hour: colorAny(["--file-age-hour"], isDark ? "#f3db6a" : "#bea400"),
      day: colorAny(["--file-age-day"], isDark ? "#ded573" : "#9a8f00"),
      week: colorAny(["--file-age-week"], isDark ? "#c6c481" : "#7d7800"),
      month: colorAny(["--file-age-month"], isDark ? "#adae8f" : "#676635"),
      older: colorAny(["--file-age-old"], isDark ? "#9e9e9a" : "#5e5e56"),
      undated: neutralFallback,
    }),
    resolveFamilyHex,
  });
  if (doc && typeof doc === "object") {
    hostVizThemeCache.set(doc, { themeKey, mbRef: mb, palette });
  }
  return palette;
}

/**
 * Manage one invisible anchored span inside a Canvas2D stage for Metabrowser's shared
 * `mb.tooltip`. Anchors to the hovered mark's bounding box (never chasing pointer moves
 * within the same mark, per Design System "A Tooltip Holds Still"), and hides strictly
 * within `stageEl` ("A Surface Puts Away Only Its Own Tooltip").
 *
 * @param {Document} doc
 * @param {HTMLElement} stageEl
 * @param {MetabrowserPublicSdk} mb
 */
export function createStageTooltipAnchor(doc, stageEl, mb) {
  const anchor = doc.createElement("span");
  anchor.className = "ca-tip-anchor";
  anchor.setAttribute("aria-hidden", "true");
  stageEl.append(anchor);
  /** @type {string | null} */
  let shownKey = null;

  return Object.freeze({
    /**
     * @param {string} key
     * @param {{ x: number, y: number, w: number, h: number }} rect
     * @param {string} html
     */
    show(key, rect, html) {
      if (!mb.tooltip) {
        return;
      }
      if (shownKey === key) {
        // Keep anchor stationary while hovering the same mark.
        mb.tooltip.show(html, anchor);
        return;
      }
      shownKey = key;
      anchor.style.left = `${Math.round(rect.x)}px`;
      anchor.style.top = `${Math.round(rect.y)}px`;
      anchor.style.width = `${Math.max(4, Math.round(rect.w))}px`;
      anchor.style.height = `${Math.max(4, Math.round(rect.h))}px`;
      mb.tooltip.show(html, anchor);
    },
    hide() {
      shownKey = null;
      mb.tooltip?.hide?.(stageEl);
    },
    dispose() {
      shownKey = null;
      mb.tooltip?.hide?.(stageEl);
      anchor.remove();
    },
  });
}
