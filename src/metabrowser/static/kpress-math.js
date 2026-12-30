// On-demand KPress KaTeX enhancement and per-fontset Math Text metric bridge.
//
// Loading tier: on demand. Imported dynamically by `mb.kpressInitMath()` only when a
// rendered KPress document actually contains `.kpress-math-render` nodes, adding zero
// bytes to non-math pages and zero bytes to the startup-script budget.
//
// Implements KPress's documented host Math Text contract (`katex-text-face.css` +
// `kpressMathText` in `katex-math-runtime.js`):
//   - `kpress`: uses KPress's native PT Serif / Source Sans 3 composites & metrics.
//   - `system`: sets `data-kpress-math-text="katex"` so KPress uses stock KaTeX Computer Modern
//     without overriding Metabrowser's host prose font stack.
//   - any other cached fontset (`public`, `hanken`, `hyperlegible`, `noto`, `plex`, or custom):
//     measures the compiled `"MB Math Text - <id>"` and `"MB Math Text Sans - <id>"`
//     composites at their exact pinned weights, installs scaled KaTeX Greek `@font-face`
//     rules (`"MB Math Greek - <id>"` / `"MB Math Greek Sans - <id>"`), updates
//     `globalThis.kpressKatexTextMetrics`, and renders every math node through
//     `kpressMathText.render()`.

/**
 * @typedef {[number, number, number, number, number]} KatexGlyphMetric
 * @typedef {Record<string, KatexGlyphMetric>} KatexMetricTable
 * @typedef {{
 *   "Main-Regular": KatexMetricTable,
 *   "Main-Bold": KatexMetricTable,
 *   "Main-Italic": KatexMetricTable,
 *   "Main-BoldItalic": KatexMetricTable,
 *   "Math-Italic": KatexMetricTable,
 *   "Math-BoldItalic": KatexMetricTable,
 *   scale?: Record<string, number>,
 *   family?: string,
 *   fonts?: string[],
 * }} KatexRoleTables
 * @typedef {KatexRoleTables & {
 *   sans: KatexRoleTables,
 *   katex: KatexRoleTables,
 * }} KatexMetricsBundle
 * @typedef {{
 *   render(
 *     tex: string,
 *     node: HTMLElement,
 *     katexOptions?: { displayMode?: boolean; throwOnError?: boolean },
 *     options?: { isSansContext?: (node: HTMLElement) => boolean },
 *   ): Promise<{ status: string }>,
 *   installTablesFor(node: HTMLElement, options?: { isSansContext?: (node: HTMLElement) => boolean }): string | null,
 *   restore(): void,
 *   complete(): void,
 * }} KpressMathRuntime
 */

const LATIN_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
const LATIN_AND_DIGITS = `0123456789${LATIN_CHARS}`;

/** Reference heights in stock KaTeX fonts (em), matching KPress's `katex_text_metrics.py`. */
const KATEX_MAIN_REGULAR_CAP_H = 0.68333;
const KATEX_MAIN_BOLD_CAP_H = 0.68611;
const KATEX_MATH_ITALIC_X_H = 0.441;
const KATEX_MATH_BOLD_ITALIC_X_H = 0.452;

const UPRIGHT_GREEK_LO = 915;
const UPRIGHT_GREEK_HI = 937;
const ITALIC_GREEK_LO = 915;
const ITALIC_GREEK_HI = 1013;

/** @type {KatexMetricsBundle | null} */
let stockMetrics = null;
/** @type {CSSStyleSheet | null} */
let greekSheet = null;
/** @type {Map<string, { metrics: KatexMetricsBundle; greekCss: string }>} */
const builtProfileCache = new Map();
let activeProfileKey = "";
let mathGeneration = 0;

/** @returns {Window & { kpressMathText?: KpressMathRuntime; kpressKatexTextMetrics?: KatexMetricsBundle; katex?: unknown }} */
function mathHost() {
  return /** @type {Window & { kpressMathText?: KpressMathRuntime; kpressKatexTextMetrics?: KatexMetricsBundle; katex?: unknown }} */ (
    /** @type {unknown} */ (globalThis)
  );
}

/** @param {number} value @param {number} digits */
function roundTo(value, digits) {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

/** @param {number} value @param {number} lo @param {number} hi */
function clamp(value, lo, hi) {
  return Math.min(hi, Math.max(lo, value));
}

/** @param {string} raw @param {boolean} displayMode */
function stripMathDelimiters(raw, displayMode) {
  const trimmed = raw.trim();
  if (displayMode && trimmed.startsWith("\\[") && trimmed.endsWith("\\]")) {
    return trimmed.slice(2, -2).trim();
  }
  if (!displayMode && trimmed.startsWith("\\(") && trimmed.endsWith("\\)")) {
    return trimmed.slice(2, -2).trim();
  }
  return trimmed;
}

/** @param {string} cssValue @param {number} fallback */
function parseWeightVar(cssValue, fallback) {
  const parsed = Number.parseInt(cssValue.trim(), 10);
  return Number.isFinite(parsed) && parsed >= 100 && parsed <= 900 ? parsed : fallback;
}

/** @param {string} family */
function isFontFamilyDeclared(family) {
  const fonts = document.fonts;
  if (!fonts || typeof fonts.forEach !== "function") {
    return false;
  }
  const needle = family.toLowerCase();
  let found = false;
  fonts.forEach((face) => {
    if (face.family.replace(/^["']|["']$/g, "").toLowerCase() === needle) {
      found = true;
    }
  });
  return found;
}

/** @param {string} cssText */
function setGreekStylesheet(cssText) {
  if (
    typeof CSSStyleSheet !== "function" ||
    typeof CSSStyleSheet.prototype.replaceSync !== "function" ||
    !Array.isArray(document.adoptedStyleSheets)
  ) {
    return;
  }
  if (!greekSheet) {
    greekSheet = new CSSStyleSheet();
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, greekSheet];
  }
  greekSheet.replaceSync(cssText);
}

/**
 * Locate same-origin KPress KaTeX font URLs from already-loaded KPress KaTeX stylesheets.
 *
 * @returns {{ mainRegular: string; mainBold: string; mathItalic: string; mathBoldItalic: string } | null}
 */
function findKatexGreekUrls() {
  const origin = globalThis.location?.origin;
  if (!origin) {
    return null;
  }
  /** @type {{ mainRegular?: string; mainBold?: string; mathItalic?: string; mathBoldItalic?: string }} */
  const found = {};
  const targets = [
    ["mainRegular", "KaTeX_Main-Regular.woff2"],
    ["mainBold", "KaTeX_Main-Bold.woff2"],
    ["mathItalic", "KaTeX_Math-Italic.woff2"],
    ["mathBoldItalic", "KaTeX_Math-BoldItalic.woff2"],
  ];

  for (const sheet of Array.from(document.styleSheets)) {
    const href = sheet.href || "";
    if (!href.includes("/kpress-static/") || !href.includes("/katex/")) {
      continue;
    }
    let rules;
    try {
      rules = sheet.cssRules;
    } catch {
      continue;
    }
    for (const rule of Array.from(rules)) {
      if (rule.type !== CSSRule.FONT_FACE_RULE) {
        continue;
      }
      const text = rule.cssText;
      for (const [key, filename] of targets) {
        if (found[/** @type {keyof typeof found} */ (key)] || !text.includes(filename)) {
          continue;
        }
        const match = text.match(/url\(["']?([^"')]+)["']?\)/);
        if (!match?.[1]) {
          continue;
        }
        try {
          const resolved = new URL(match[1], href);
          if (resolved.origin === origin && resolved.pathname.startsWith("/kpress-static/")) {
            found[/** @type {keyof typeof found} */ (key)] = resolved.pathname;
          }
        } catch {
          // Ignore malformed stylesheet URL.
        }
      }
    }
  }

  if (found.mainRegular && found.mainBold && found.mathItalic && found.mathBoldItalic) {
    return {
      mainRegular: found.mainRegular,
      mainBold: found.mainBold,
      mathItalic: found.mathItalic,
      mathBoldItalic: found.mathBoldItalic,
    };
  }
  return null;
}

/**
 * Invalidate KPress's internal `installedSet` cache using only its public runtime API
 * (`installTablesFor` + `restore`) so updated metric tables take effect immediately.
 *
 * @param {KpressMathRuntime} runtime
 */
function invalidateInstalledMetrics(runtime) {
  const probe = document.createElement("span");
  probe.dataset.kpressMathText = "katex";
  try {
    runtime.installTablesFor(probe);
    runtime.restore();
  } catch {
    // Ignore if KaTeX has not attached __setFontMetrics yet.
  }
}

/**
 * Measure Latin (and optionally digit) glyph metrics from a loaded composite family at
 * 1000 px on an offscreen canvas, merging over the stock KaTeX table while preserving
 * TeX accent skews and scaling Greek code points to match cap-height / x-height.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} fontSpec
 * @param {KatexMetricTable} stockBase
 * @param {KatexMetricTable} greekSource
 * @param {string} chars
 * @param {{ greekLo: number; greekHi: number; scale: number }} greekCfg
 * @returns {KatexMetricTable}
 */
function buildSingleTable(ctx, fontSpec, stockBase, greekSource, chars, greekCfg) {
  /** @type {KatexMetricTable} */
  const out = { ...stockBase };
  ctx.font = fontSpec;

  for (const ch of chars) {
    const cp = String(ch.codePointAt(0));
    const m = ctx.measureText(ch);
    const width = roundTo(m.width / 1000, 5);
    const height = roundTo(Math.max(0, m.actualBoundingBoxAscent / 1000), 5);
    const depth = roundTo(Math.max(0, m.actualBoundingBoxDescent / 1000), 5);
    const italic = roundTo(Math.max(0, (m.actualBoundingBoxRight - m.width) / 1000), 5);
    const stockRow = stockBase[cp];
    const skew = stockRow ? stockRow[3] : 0;
    if (width > 0 && height > 0) {
      out[cp] = [depth, height, italic, skew, width];
    }
  }

  const s = greekCfg.scale;
  for (const [cp, row] of Object.entries(greekSource)) {
    const code = Number.parseInt(cp, 10);
    if (code >= greekCfg.greekLo && code <= greekCfg.greekHi) {
      out[cp] = [
        roundTo(row[0] * s, 5),
        roundTo(row[1] * s, 5),
        roundTo(row[2] * s, 5),
        roundTo(row[3] * s, 5),
        roundTo(row[4] * s, 5),
      ];
    }
  }
  return out;
}

/**
 * Measure a single glyph height in em at 1000 px.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} fontSpec
 * @param {string} ch
 */
function measureGlyphHeight(ctx, fontSpec, ch) {
  ctx.font = fontSpec;
  const m = ctx.measureText(ch);
  const height = m.actualBoundingBoxAscent / 1000;
  return Number.isFinite(height) && height > 0.1 ? height : 0;
}

/**
 * Build the 6 KaTeX metric tables and 4 Greek `@font-face` rules for one role (serif or sans).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} family
 * @param {string} greekFamily
 * @param {number} regWeight
 * @param {number} boldWeight
 * @param {KatexRoleTables} stockKatex
 * @param {{ mainRegular: string; mainBold: string; mathItalic: string; mathBoldItalic: string } | null} greekUrls
 * @returns {{ tables: KatexRoleTables; greekCss: string }}
 */
function buildRoleMathProfile(
  ctx,
  family,
  greekFamily,
  regWeight,
  boldWeight,
  stockKatex,
  greekUrls,
) {
  const regNormalSpec = `normal ${regWeight} 1000px "${family}"`;
  const boldNormalSpec = `normal ${boldWeight} 1000px "${family}"`;
  const regItalicSpec = `italic ${regWeight} 1000px "${family}"`;
  const boldItalicSpec = `italic ${boldWeight} 1000px "${family}"`;

  const capReg = measureGlyphHeight(ctx, regNormalSpec, "H");
  const capBold = measureGlyphHeight(ctx, boldNormalSpec, "H");
  const xIt = measureGlyphHeight(ctx, regItalicSpec, "x");
  const xBoldIt = measureGlyphHeight(ctx, boldItalicSpec, "x");

  const scaleMainReg =
    capReg > 0 ? roundTo(clamp(capReg / KATEX_MAIN_REGULAR_CAP_H, 0.75, 1.35), 4) : 1;
  const scaleMainBold =
    capBold > 0 ? roundTo(clamp(capBold / KATEX_MAIN_BOLD_CAP_H, 0.75, 1.35), 4) : 1;
  const scaleMathIt = xIt > 0 ? roundTo(clamp(xIt / KATEX_MATH_ITALIC_X_H, 0.75, 1.35), 4) : 1;
  const scaleMathBoldIt =
    xBoldIt > 0 ? roundTo(clamp(xBoldIt / KATEX_MATH_BOLD_ITALIC_X_H, 0.75, 1.35), 4) : 1;

  const mainRegular = buildSingleTable(
    ctx,
    regNormalSpec,
    stockKatex["Main-Regular"],
    stockKatex["Main-Regular"],
    LATIN_AND_DIGITS,
    { greekLo: UPRIGHT_GREEK_LO, greekHi: UPRIGHT_GREEK_HI, scale: scaleMainReg },
  );
  const mainBold = buildSingleTable(
    ctx,
    boldNormalSpec,
    stockKatex["Main-Bold"],
    stockKatex["Main-Bold"],
    LATIN_AND_DIGITS,
    { greekLo: UPRIGHT_GREEK_LO, greekHi: UPRIGHT_GREEK_HI, scale: scaleMainBold },
  );
  const mathItalic = buildSingleTable(
    ctx,
    regItalicSpec,
    stockKatex["Math-Italic"],
    stockKatex["Math-Italic"],
    LATIN_CHARS,
    { greekLo: ITALIC_GREEK_LO, greekHi: ITALIC_GREEK_HI, scale: scaleMathIt },
  );
  const mainItalic = buildSingleTable(
    ctx,
    regItalicSpec,
    stockKatex["Main-Italic"],
    stockKatex["Math-Italic"],
    LATIN_CHARS,
    { greekLo: ITALIC_GREEK_LO, greekHi: ITALIC_GREEK_HI, scale: scaleMathIt },
  );
  const mathBoldItalic = buildSingleTable(
    ctx,
    boldItalicSpec,
    stockKatex["Math-BoldItalic"],
    stockKatex["Math-BoldItalic"],
    LATIN_CHARS,
    { greekLo: ITALIC_GREEK_LO, greekHi: ITALIC_GREEK_HI, scale: scaleMathBoldIt },
  );
  const mainBoldItalic = buildSingleTable(
    ctx,
    boldItalicSpec,
    stockKatex["Main-BoldItalic"],
    stockKatex["Math-BoldItalic"],
    LATIN_CHARS,
    { greekLo: ITALIC_GREEK_LO, greekHi: ITALIC_GREEK_HI, scale: scaleMathBoldIt },
  );

  const greekRules = [];
  if (greekUrls) {
    /** @type {Array<[string, number, number, string, string]>} */
    const slots = [
      ["normal", regWeight, scaleMainReg, greekUrls.mainRegular, "U+0391-03A9"],
      ["italic", regWeight, scaleMathIt, greekUrls.mathItalic, "U+0370-03FF"],
      ["normal", boldWeight, scaleMainBold, greekUrls.mainBold, "U+0391-03A9"],
      ["italic", boldWeight, scaleMathBoldIt, greekUrls.mathBoldItalic, "U+0370-03FF"],
    ];
    for (const [style, weight, scale, url, range] of slots) {
      const pct = roundTo(scale * 100, 2);
      greekRules.push(
        `@font-face {\n` +
          `  font-family: "${greekFamily}";\n` +
          `  font-style: ${style};\n` +
          `  font-weight: ${weight};\n` +
          `  font-display: block;\n` +
          `  size-adjust: ${pct}%;\n` +
          `  src: url("${url}") format("woff2");\n` +
          `  unicode-range: ${range};\n` +
          `}`,
      );
    }
  }

  return {
    tables: {
      "Main-Regular": mainRegular,
      "Main-Bold": mainBold,
      "Main-Italic": mainItalic,
      "Main-BoldItalic": mainBoldItalic,
      "Math-Italic": mathItalic,
      "Math-BoldItalic": mathBoldItalic,
      scale: {
        "Main-Regular": scaleMainReg,
        "Main-Bold": scaleMainBold,
        "Main-Italic": scaleMathIt,
        "Math-Italic": scaleMathIt,
        "Main-BoldItalic": scaleMathBoldIt,
        "Math-BoldItalic": scaleMathBoldIt,
      },
      family,
      fonts: [
        `${regWeight} 1em '${family}'`,
        `italic ${regWeight} 1em '${family}'`,
        `${boldWeight} 1em '${family}'`,
        `italic ${boldWeight} 1em '${family}'`,
      ],
    },
    greekCss: greekRules.join("\n\n"),
  };
}

/**
 * Synchronize `globalThis.kpressKatexTextMetrics` and the scaled Greek stylesheet with
 * the active Metabrowser fontset.
 *
 * @param {KpressMathRuntime} runtime
 * @param {number} generation
 * @returns {Promise<boolean>}
 */
async function syncFontsetMathProfile(runtime, generation) {
  const host = mathHost();
  if (!stockMetrics && host.kpressKatexTextMetrics) {
    stockMetrics = host.kpressKatexTextMetrics;
  }
  if (!stockMetrics) {
    return false;
  }

  const root = document.documentElement;
  const fontId = root.getAttribute("data-app-font") || "public";
  const meta = window.METABROWSER_SETTINGS?.FONTSETS?.[fontId];
  const isSystem = meta?.delivery === "system" || fontId === "system";

  if (isSystem) {
    root.setAttribute("data-kpress-math-text", "katex");
    if (activeProfileKey !== "system") {
      setGreekStylesheet("");
      host.kpressKatexTextMetrics = stockMetrics;
      invalidateInstalledMetrics(runtime);
      activeProfileKey = "system";
    }
    return true;
  }

  if (fontId === "kpress") {
    root.removeAttribute("data-kpress-math-text");
    if (activeProfileKey !== "kpress") {
      setGreekStylesheet("");
      host.kpressKatexTextMetrics = stockMetrics;
      invalidateInstalledMetrics(runtime);
      activeProfileKey = "kpress";
    }
    return true;
  }

  const serifFamily = `MB Math Text - ${fontId}`;
  const sansFamily = `MB Math Text Sans - ${fontId}`;
  const hasSerif = isFontFamilyDeclared(serifFamily);
  const hasSans = isFontFamilyDeclared(sansFamily);
  if (!hasSerif && !hasSans) {
    // Uncached fontset offline: fall back honestly to stock KaTeX metrics/faces.
    root.setAttribute("data-kpress-math-text", "katex");
    if (activeProfileKey !== "katex-fallback") {
      setGreekStylesheet("");
      host.kpressKatexTextMetrics = stockMetrics;
      invalidateInstalledMetrics(runtime);
      activeProfileKey = "katex-fallback";
    }
    return true;
  }

  root.removeAttribute("data-kpress-math-text");

  const computed = getComputedStyle(root);
  const proseReg = parseWeightVar(computed.getPropertyValue("--mb-prose-body-weight"), 400);
  const proseBold = parseWeightVar(computed.getPropertyValue("--mb-prose-bold-weight"), 700);
  const sansReg = parseWeightVar(computed.getPropertyValue("--weight-normal"), 400);
  const sansBold = parseWeightVar(computed.getPropertyValue("--weight-bold"), 700);
  const cssHref = document.getElementById("app-fontset-css")?.getAttribute("href") || fontId;
  const cacheKey = `${fontId}|${cssHref}|${proseReg}|${proseBold}|${sansReg}|${sansBold}`;

  if (activeProfileKey === cacheKey) {
    return true;
  }

  let built = builtProfileCache.get(cacheKey);
  if (!built) {
    // Wait for the active fontset's math composites to finish loading before measuring.
    const loadSpecs = [];
    if (hasSerif) {
      loadSpecs.push(
        `normal ${proseReg} 1em "${serifFamily}"`,
        `italic ${proseReg} 1em "${serifFamily}"`,
        `normal ${proseBold} 1em "${serifFamily}"`,
        `italic ${proseBold} 1em "${serifFamily}"`,
      );
    }
    if (hasSans) {
      loadSpecs.push(
        `normal ${sansReg} 1em "${sansFamily}"`,
        `italic ${sansReg} 1em "${sansFamily}"`,
        `normal ${sansBold} 1em "${sansFamily}"`,
        `italic ${sansBold} 1em "${sansFamily}"`,
      );
    }
    if (document.fonts && typeof document.fonts.load === "function") {
      await Promise.allSettled(loadSpecs.map((spec) => document.fonts.load(spec, "Aa0")));
    }
    if (generation !== mathGeneration) {
      return false;
    }

    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return false;
    }
    const greekUrls = findKatexGreekUrls();
    const serifResult = hasSerif
      ? buildRoleMathProfile(
          ctx,
          serifFamily,
          `MB Math Greek - ${fontId}`,
          proseReg,
          proseBold,
          stockMetrics.katex,
          greekUrls,
        )
      : { tables: stockMetrics, greekCss: "" };
    const sansResult = hasSans
      ? buildRoleMathProfile(
          ctx,
          sansFamily,
          `MB Math Greek Sans - ${fontId}`,
          sansReg,
          sansBold,
          stockMetrics.katex,
          greekUrls,
        )
      : { tables: stockMetrics.sans, greekCss: "" };

    /** @type {KatexMetricsBundle} */
    const metrics = {
      "Main-Regular": serifResult.tables["Main-Regular"],
      "Main-Bold": serifResult.tables["Main-Bold"],
      "Main-Italic": serifResult.tables["Main-Italic"],
      "Main-BoldItalic": serifResult.tables["Main-BoldItalic"],
      "Math-Italic": serifResult.tables["Math-Italic"],
      "Math-BoldItalic": serifResult.tables["Math-BoldItalic"],
      scale: serifResult.tables.scale,
      family: serifResult.tables.family,
      fonts: serifResult.tables.fonts,
      sans: sansResult.tables,
      katex: stockMetrics.katex,
    };
    const greekCss = [serifResult.greekCss, sansResult.greekCss].filter(Boolean).join("\n\n");
    built = { metrics, greekCss };
    builtProfileCache.set(cacheKey, built);
  }

  if (generation !== mathGeneration) {
    return false;
  }
  setGreekStylesheet(built.greekCss);
  host.kpressKatexTextMetrics = built.metrics;
  invalidateInstalledMetrics(runtime);
  activeProfileKey = cacheKey;
  return true;
}

/**
 * True when *el* sits inside a host container whose prose font hook resolves to sans
 * (e.g., UI prose surfaces or the global sans reading mode).
 *
 * @param {HTMLElement} el
 */
function isHostSansProseContext(el) {
  const sansFont = getComputedStyle(document.documentElement)
    .getPropertyValue("--prose-sans-font")
    .trim();
  if (!sansFont) {
    return false;
  }
  return getComputedStyle(el).getPropertyValue("--kpress-host-font-prose").trim() === sansFont;
}

/**
 * Enhance all KPress KaTeX math nodes under *root* using KPress's `kpressMathText`
 * runtime and the active fontset's Math Text composites + measured metrics.
 *
 * @param {ParentNode} root
 * @param {{ force?: boolean }} [options]
 * @returns {Promise<number>} Number of math nodes rendered.
 */
export async function enhanceKpressMath(root, options = {}) {
  const nodes = /** @type {HTMLElement[]} */ (
    Array.from(root.querySelectorAll(".kpress-math-render")).filter(
      (el) => el instanceof HTMLElement,
    )
  );
  if (!nodes.length) {
    return 0;
  }
  const host = mathHost();
  const runtime = host.kpressMathText;
  if (!runtime || typeof runtime.render !== "function" || !host.katex) {
    return 0;
  }

  const generation = ++mathGeneration;
  const ready = await syncFontsetMathProfile(runtime, generation);
  if (!ready || generation !== mathGeneration) {
    return 0;
  }

  const force = options.force === true;
  /** @type {Array<Promise<boolean>>} */
  const pending = [];
  for (const node of nodes) {
    const mathContainer = node.closest("[data-kpress-math]");
    if (!(mathContainer instanceof HTMLElement)) {
      continue;
    }
    if (!force && mathContainer.dataset.kpressMathRendered === "true") {
      continue;
    }
    const displayMode = mathContainer.getAttribute("data-kpress-math") === "display";
    const source =
      typeof node.dataset.kpressMathSource === "string" && node.dataset.kpressMathSource.length > 0
        ? node.dataset.kpressMathSource
        : stripMathDelimiters(node.textContent || "", displayMode);
    if (!source) {
      continue;
    }
    pending.push(
      runtime
        .render(
          source,
          node,
          { displayMode, throwOnError: false },
          { isSansContext: isHostSansProseContext },
        )
        .then((result) => {
          if (result.status === "superseded") {
            return false;
          }
          mathContainer.dataset.kpressMathRendered = "true";
          return true;
        })
        .catch(() => {
          // Semantic MathML stays readable if KaTeX enhancement fails.
          delete mathContainer.dataset.kpressMathRendered;
          return false;
        }),
    );
  }

  const results = await Promise.all(pending);
  runtime.complete();
  return results.filter(Boolean).length;
}
