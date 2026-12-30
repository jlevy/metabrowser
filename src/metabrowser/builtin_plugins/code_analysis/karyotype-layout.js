// Pure, browserless layout, Symbol-DNA barcode painting, coupling spark ridges,
// cross-track synteny hover arcs, magnified L1->Ln Micro-Locus strip, and hit-testing
// for the Codebase Karyotype & Symbol Micro-Locus Browser (emulating vizz `karyotype_genome`).
//
// Clicking any symbol block in the Micro-Locus strip returns `{ type: "symbol",
// servedPath, line: startLine, endLine }` so the Code tab navigates straight to
// `#Lstart-Lend` in Metabrowser's Source view.

import { formatCount, joinServedPath, normalizeFolderPath } from "./code-analysis-model.js";

/** Symbol-DNA 5-code legend labels (matching graph_model.py `_BARCODE_KIND_CODE`). */
export const DNA_LEGEND = Object.freeze([
  Object.freeze({ code: 1, label: "Types" }),
  Object.freeze({ code: 2, label: "Functions" }),
  Object.freeze({ code: 3, label: "Methods" }),
  Object.freeze({ code: 4, label: "Data" }),
  Object.freeze({ code: 5, label: "Aliases" }),
]);

/** @type {Record<string, number>} */
const KIND_TO_DNA = Object.freeze({
  class: 1,
  interface: 1,
  struct: 1,
  trait: 1,
  enum: 1,
  module: 1,
  function: 2,
  macro: 2,
  theorem: 2,
  lemma: 2,
  def: 2,
  method: 3,
  constructor: 3,
  constant: 4,
  variable: 4,
  field: 4,
  property: 4,
  type_alias: 5,
  type: 5,
});

/**
 * @typedef {{
 *   name: string,
 *   kind: string,
 *   startLine: number,
 *   endLine: number,
 *   dnaCode: number,
 * }} KaryoSymbol
 */

/**
 * @typedef {{
 *   path: string,
 *   servedPath: string,
 *   name: string,
 *   dir: string,
 *   fileType: string,
 *   codeLines: number,
 *   physicalLines: number,
 *   inDegree: number,
 *   outDegree: number,
 *   symbolCount: number,
 *   symbols: KaryoSymbol[],
 *   barcode: number[],
 *   matched: boolean,
 * }} KaryoFile
 */

/**
 * @typedef {{
 *   file: KaryoFile,
 *   trackIdx: number,
 *   x: number,
 *   y: number,
 *   w: number,
 *   h: number,
 *   cx: number,
 *   cy: number,
 *   rect: { x: number, y: number, w: number, h: number },
 * }} KaryoBand
 */

/**
 * @typedef {{
 *   id: string,
 *   label: string,
 *   loc: number,
 *   fileCount: number,
 *   y: number,
 *   h: number,
 *   ridgeY: number,
 *   ridgeH: number,
 *   bandY: number,
 *   bandH: number,
 *   trackX: number,
 *   trackW: number,
 *   labelW: number,
 *   bands: KaryoBand[],
 * }} KaryoTrack
 */

/**
 * @typedef {{
 *   symbol: KaryoSymbol,
 *   code: number,
 *   x: number,
 *   y: number,
 *   w: number,
 *   h: number,
 *   rect: { x: number, y: number, w: number, h: number },
 * }} LocusBlock
 */

/**
 * @typedef {{
 *   w: number,
 *   h: number,
 *   tracks: KaryoTrack[],
 *   bands: KaryoBand[],
 *   bandByPath: Map<string, KaryoBand>,
 *   outEdgesByPath: Map<string, Array<{ target: string, inCycle: boolean }>>,
 *   inEdgesByPath: Map<string, Array<{ source: string, inCycle: boolean }>>,
 *   maxCoupling: number,
 *   strip: { x: number, y: number, w: number, h: number },
 *   defaultFile: KaryoFile | null,
 *   defaultBlocks: LocusBlock[],
 *   activeStripFile: KaryoFile | null,
 *   activeStripBlocks: LocusBlock[],
 * }} KaryotypeLayout
 */

/** @param {number} n @param {number} lo @param {number} hi */
function clamp(n, lo, hi) {
  return n < lo ? lo : n > hi ? hi : n;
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
 * Compute proportional symbol blocks inside the bottom magnified Micro-Locus strip.
 *
 * @param {KaryoFile | null} file
 * @param {{ x: number, y: number, w: number, h: number }} strip
 * @returns {LocusBlock[]}
 */
export function computeLocusBlocks(file, strip) {
  if (!file || !strip || strip.w < 24 || !file.symbols.length) {
    return [];
  }
  const syms = [...file.symbols].sort(
    (a, b) => a.startLine - b.startLine || a.endLine - b.endLine || a.name.localeCompare(b.name),
  );
  const innerX = strip.x + 8;
  const innerW = Math.max(20, strip.w - 16);
  const bodyY = strip.y + 24;
  const bodyH = Math.max(22, strip.h - 40);
  const gap = syms.length > 24 ? 1.5 : 3;
  const availW = Math.max(16, innerW - gap * Math.max(0, syms.length - 1));
  const weights = syms.map((s) => Math.sqrt(Math.max(1, s.endLine - s.startLine + 1)) + 0.85);
  const wSum = weights.reduce((acc, v) => acc + v, 0) || 1;

  /** @type {LocusBlock[]} */
  const blocks = [];
  let cx = innerX;
  for (let i = 0; i < syms.length; i += 1) {
    const w = Math.min(Math.max(4, (weights[i] / wSum) * availW), innerX + innerW - cx);
    if (w <= 1) {
      break;
    }
    const rect = { x: cx, y: bodyY, w, h: bodyH };
    blocks.push({ symbol: syms[i], code: syms[i].dnaCode, x: cx, y: bodyY, w, h: bodyH, rect });
    cx += w + gap;
  }
  return blocks;
}

/**
 * Collect KaryoFile records from `/graph` (with `/report` fallback for non-graph folders).
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {import("./code-analysis-model.js").CodeAnalysisState} state
 * @returns {KaryoFile[]}
 */
function collectKaryoFiles(report, graph, state) {
  const basePath = normalizeFolderPath(report?.path ?? graph?.path);
  /** @type {Map<string, KaryoFile>} */
  const byPath = new Map();

  const graphFiles = Array.isArray(graph?.files) ? graph.files : [];
  for (const gf of graphFiles) {
    if (!gf || typeof gf !== "object" || typeof gf.path !== "string" || !gf.path) {
      continue;
    }
    const lang = String(gf.language ?? "unknown");
    const rawSyms = Array.isArray(gf.symbols) ? gf.symbols : [];
    /** @type {KaryoSymbol[]} */
    const symbols = [];
    for (const s of rawSyms) {
      if (!s || typeof s !== "object" || typeof s.name !== "string" || !s.name) {
        continue;
      }
      const startLine = Math.max(1, Number(s.start_line) || 1);
      const endLine = Math.max(startLine, Number(s.end_line) || startLine);
      const kind = String(s.kind ?? "symbol");
      symbols.push({
        name: s.name,
        kind,
        startLine,
        endLine,
        dnaCode: KIND_TO_DNA[kind] ?? 5,
      });
    }
    const codeLines = Number(gf.code_lines ?? gf.physical_lines ?? 0) || 1;
    const physicalLines = Math.max(
      codeLines,
      Number(gf.physical_lines) || 0,
      symbols.reduce((m, s) => Math.max(m, s.endLine), 1),
    );
    const barcode = Array.isArray(gf.barcode)
      ? gf.barcode.map((/** @type {unknown} */ v) => Number(v) || 0)
      : [];
    byPath.set(gf.path, {
      path: gf.path,
      servedPath: String(gf.served_path ?? joinServedPath(basePath, gf.path)),
      name: baseName(gf.path),
      dir: String(gf.dir ?? dirName(gf.path)),
      fileType: lang,
      codeLines,
      physicalLines,
      inDegree: Number(gf.in_degree) || 0,
      outDegree: Number(gf.out_degree) || 0,
      symbolCount: Number(gf.symbol_count) || symbols.length,
      symbols,
      barcode,
      matched: matchesFilter(gf.path, lang, state),
    });
  }

  // Fallback / enrichment from `/report` files so non-graph folders still show SLOC loci.
  const reportFiles = Array.isArray(report?.files)
    ? report.files
    : Array.isArray(report?.views?.largest?.files)
      ? report.views.largest.files
      : [];
  for (const rf of reportFiles) {
    if (!rf || typeof rf !== "object" || typeof rf.path !== "string" || !rf.path) {
      continue;
    }
    if (byPath.has(rf.path)) {
      continue;
    }
    const cls =
      rf.classification && typeof rf.classification === "object" ? rf.classification : null;
    const allM = rf.metrics?.all && typeof rf.metrics.all === "object" ? rf.metrics.all : null;
    const fileType = String(rf.file_type ?? cls?.file_type ?? "unknown");
    const codeLines =
      Number(rf.code_lines ?? allM?.code_lines ?? rf.physical_lines ?? 0) ||
      Math.max(1, Math.round((Number(rf.bytes) || 0) / 42));
    const physicalLines = Math.max(
      codeLines,
      Number(rf.physical_lines ?? allM?.physical_lines ?? 0) || codeLines,
    );
    byPath.set(rf.path, {
      path: rf.path,
      servedPath: String(rf.served_path ?? joinServedPath(basePath, rf.path)),
      name: baseName(rf.path),
      dir: dirName(rf.path),
      fileType,
      codeLines,
      physicalLines,
      inDegree: 0,
      outDegree: 0,
      symbolCount: 0,
      symbols: [],
      barcode: [],
      matched: matchesFilter(rf.path, fileType, state),
    });
  }

  return [...byPath.values()];
}

/**
 * Compute deterministic Codebase Karyotype tracks, sqrt-SLOC file loci, and default
 * Micro-Locus symbol strip layout.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {import("./code-analysis-model.js").CodeAnalysisState} state
 * @param {{ w: number, h: number }} dims
 * @returns {KaryotypeLayout}
 */
export function computeKaryotypeLayout(report, graph, state, dims) {
  const w = Math.max(260, Math.round(dims.w || 760));
  const h = Math.max(260, Math.round(dims.h || 440));
  const files = collectKaryoFiles(report, graph, state);

  /** @type {Map<string, KaryoFile[]>} */
  const byDir = new Map();
  for (const f of files) {
    const key = f.dir || "(root)";
    let list = byDir.get(key);
    if (!list) {
      list = [];
      byDir.set(key, list);
    }
    list.push(f);
  }

  const groups = [...byDir.entries()]
    .map(([id, list]) => {
      let loc = 0;
      for (const f of list) {
        loc += f.codeLines;
      }
      list.sort((a, b) => b.codeLines - a.codeLines || a.path.localeCompare(b.path));
      return { id, label: id, files: list, loc };
    })
    .sort((a, b) => b.loc - a.loc || a.id.localeCompare(b.id));

  const chosen = groups.slice(0, h >= 440 ? 8 : 6);
  const stripH = 98;
  const strip = { x: 10, y: Math.max(64, h - stripH - 8), w: Math.max(80, w - 20), h: stripH };
  const topY = 26;
  const karyoH = Math.max(72, strip.y - topY - 10);
  const labelW = clamp(Math.round(w * 0.17), 92, 152);
  const trackX = 10 + labelW + 8;
  const trackW = Math.max(80, w - trackX - 10);
  const rowGap = 6;
  const n = chosen.length;
  const rowH = n ? Math.max(22, (karyoH - rowGap * Math.max(0, n - 1)) / n) : 26;

  let maxCoupling = 1;
  for (const g of chosen) {
    for (const f of g.files) {
      maxCoupling = Math.max(maxCoupling, f.inDegree, f.outDegree);
    }
  }

  /** @type {KaryoTrack[]} */
  const tracks = [];
  /** @type {KaryoBand[]} */
  const bands = [];
  /** @type {Map<string, KaryoBand>} */
  const bandByPath = new Map();

  for (let ti = 0; ti < n; ti += 1) {
    const g = chosen[ti];
    const ry = topY + ti * (rowH + rowGap);
    const ridgeH = clamp(rowH * 0.28, 6, 14);
    const bandY = ry + ridgeH + 2;
    const bandH = Math.max(12, rowH - ridgeH - 3);
    const gap = g.files.length > 50 ? 0.5 : 1.5;
    const availW = Math.max(20, trackW - gap * Math.max(0, g.files.length - 1));
    const weights = g.files.map((f) => Math.sqrt(Math.max(1, f.codeLines)));
    const wSum = weights.reduce((acc, v) => acc + v, 0) || 1;
    /** @type {KaryoBand[]} */
    const tBands = [];
    let bx = trackX;
    for (let fi = 0; fi < g.files.length; fi += 1) {
      const f = g.files[fi];
      const bw = Math.min(Math.max(2, (weights[fi] / wSum) * availW), trackX + trackW - bx);
      if (bw <= 0.5) {
        break;
      }
      const rect = { x: bx, y: bandY, w: bw, h: bandH };
      const band = {
        file: f,
        trackIdx: ti,
        x: bx,
        y: bandY,
        w: bw,
        h: bandH,
        cx: bx + bw * 0.5,
        cy: bandY + bandH * 0.5,
        rect,
      };
      tBands.push(band);
      bands.push(band);
      bandByPath.set(f.path, band);
      bx += bw + gap;
    }
    tracks.push({
      id: g.id,
      label: g.label,
      loc: g.loc,
      fileCount: g.files.length,
      y: ry,
      h: rowH,
      ridgeY: ry,
      ridgeH,
      bandY,
      bandH,
      trackX,
      trackW,
      labelW,
      bands: tBands,
    });
  }

  // Edge lookup for cross-track synteny hover arcs.
  /** @type {Map<string, Array<{ target: string, inCycle: boolean }>>} */
  const outEdgesByPath = new Map();
  /** @type {Map<string, Array<{ source: string, inCycle: boolean }>>} */
  const inEdgesByPath = new Map();
  for (const edge of Array.isArray(graph?.edges) ? graph.edges : []) {
    if (!edge || typeof edge.source !== "string" || typeof edge.target !== "string") {
      continue;
    }
    if (!bandByPath.has(edge.source) || !bandByPath.has(edge.target)) {
      continue;
    }
    let out = outEdgesByPath.get(edge.source);
    if (!out) {
      out = [];
      outEdgesByPath.set(edge.source, out);
    }
    out.push({ target: edge.target, inCycle: Boolean(edge.in_cycle) });
    let inc = inEdgesByPath.get(edge.target);
    if (!inc) {
      inc = [];
      inEdgesByPath.set(edge.target, inc);
    }
    inc.push({ source: edge.source, inCycle: Boolean(edge.in_cycle) });
  }

  // Pick richest default file for the resting Micro-Locus strip.
  /** @type {KaryoFile | null} */
  let defaultFile = null;
  let bestScore = -1;
  for (const b of bands) {
    const score =
      (b.file.matched ? 1000 : 0) +
      b.file.symbols.length * 100 +
      Math.log2(b.file.codeLines + 1) * 4 +
      b.file.inDegree +
      b.file.outDegree;
    if (score > bestScore) {
      bestScore = score;
      defaultFile = b.file;
    }
  }
  const defaultBlocks = computeLocusBlocks(defaultFile, strip);

  return {
    w,
    h,
    tracks,
    bands,
    bandByPath,
    outEdgesByPath,
    inEdgesByPath,
    maxCoupling,
    strip,
    defaultFile,
    defaultBlocks,
    activeStripFile: defaultFile,
    activeStripBlocks: defaultBlocks,
  };
}

/**
 * Draw the magnified `MICRO-LOCUS · <path>` bottom strip (`L1 -> Ln` symbol blocks + line ruler).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {KaryotypeLayout} L
 * @param {KaryoFile | null} file
 * @param {LocusBlock[]} blocks
 * @param {KaryoSymbol | null} hoveredSym
 * @param {import("./terrain-layout.js").PlatePalette & { dnaColors?: Record<number, string> }} pal
 */
function paintMicroLocusStrip(ctx, L, file, blocks, hoveredSym, pal) {
  const st = L.strip;
  const dna = pal.dnaColors ?? {};
  const dnaColor = (/** @type {number} */ code) => dna[code] ?? pal.link;

  ctx.fillStyle = pal.surface;
  ctx.fillRect(st.x, st.y, st.w, st.h);
  ctx.strokeStyle = pal.border;
  ctx.lineWidth = 1;
  ctx.strokeRect(st.x + 0.5, st.y + 0.5, st.w - 1, st.h - 1);

  if (!file) {
    ctx.fillStyle = pal.textMuted;
    ctx.font = `600 10px ${pal.fontSans}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText("MICRO-LOCUS · NO FILE SELECTED", st.x + 10, st.y + 8);
    return;
  }

  const accent = pal.fileColor(file.fileType);
  const maxLine = Math.max(1, file.physicalLines);
  ctx.fillStyle = accent;
  ctx.fillRect(st.x, st.y, 3, st.h);

  ctx.fillStyle = pal.text;
  ctx.font = `600 11px ${pal.fontSans}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(`MICRO-LOCUS · ${file.path}`, st.x + 10, st.y + 5);

  ctx.fillStyle = pal.textMuted;
  ctx.font = `500 10.5px ${pal.fontSans}`;
  ctx.textAlign = "right";
  ctx.fillText(
    `L1..L${maxLine} · ${formatCount(file.codeLines)} SLOC · ${blocks.length} sym · ${file.inDegree} in · ${file.outDegree} out`,
    st.x + st.w - 10,
    st.y + 5,
  );

  ctx.fillStyle = pal.borderSubtle;
  ctx.fillRect(st.x + 4, st.y + 20, Math.max(0, st.w - 8), 1);

  const innerX = st.x + 8;
  const innerW = Math.max(20, st.w - 16);
  const bodyY = st.y + 24;
  const bodyH = Math.max(22, st.h - 40);

  if (blocks.length) {
    for (const b of blocks) {
      const col = dnaColor(b.code);
      const isHov = hoveredSym === b.symbol;
      ctx.save();
      ctx.fillStyle = col;
      ctx.globalAlpha = isHov ? (pal.isDark ? 0.34 : 0.24) : pal.isDark ? 0.16 : 0.1;
      ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.globalAlpha = isHov ? 1 : 0.55;
      ctx.strokeStyle = col;
      ctx.lineWidth = isHov ? 2 : 0.9;
      ctx.strokeRect(b.x + 0.5, b.y + 0.5, Math.max(1, b.w - 1), Math.max(1, b.h - 1));
      ctx.globalAlpha = 1;
      ctx.fillStyle = col;
      ctx.fillRect(b.x, b.y, b.w, 2.5);
      if (b.w >= 34) {
        ctx.beginPath();
        ctx.rect(b.x + 3, b.y + 3, Math.max(1, b.w - 6), Math.max(1, b.h - 5));
        ctx.clip();
        ctx.fillStyle = pal.text;
        ctx.font = `${isHov ? 600 : 500} 11px ${pal.fontSans}`;
        ctx.textAlign = "left";
        ctx.textBaseline = "top";
        ctx.fillText(b.symbol.name, b.x + 4, b.y + 6);
        if (b.h >= 34) {
          ctx.fillStyle = pal.textMuted;
          ctx.font = `400 10px ${pal.fontSans}`;
          ctx.fillText(`L${b.symbol.startLine} · ${b.symbol.kind}`, b.x + 4, b.y + 21);
        }
      }
      ctx.restore();
    }
  } else if (file.barcode.some((v) => v > 0)) {
    const sw = innerW / file.barcode.length;
    for (let k = 0; k < file.barcode.length; k += 1) {
      const code = file.barcode[k];
      ctx.save();
      ctx.fillStyle = code ? dnaColor(code) : pal.borderSubtle;
      ctx.globalAlpha = code ? 0.6 : 0.35;
      ctx.fillRect(innerX + k * sw, bodyY + 4, Math.max(1, sw - 1), bodyH - 8);
      ctx.restore();
    }
  } else {
    ctx.fillStyle = pal.bg;
    ctx.fillRect(innerX, bodyY + 4, innerW, bodyH - 8);
    ctx.strokeStyle = pal.borderSubtle;
    ctx.lineWidth = 0.8;
    ctx.strokeRect(innerX + 0.5, bodyY + 4.5, innerW - 1, bodyH - 9);
    ctx.fillStyle = pal.textMuted;
    ctx.font = `500 11px ${pal.fontSans}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(
      `No parsed symbol declarations (${file.fileType} · lines 1–${maxLine})`,
      innerX + 10,
      bodyY + bodyH * 0.5,
    );
  }

  // Bottom line-number ruler (0 / 25 / 50 / 75 / 100%).
  const rulerY = st.y + st.h - 14;
  ctx.fillStyle = pal.borderSubtle;
  ctx.fillRect(innerX, rulerY, innerW, 1);
  ctx.fillStyle = pal.textMuted;
  ctx.font = `500 10px ${pal.fontSans}`;
  ctx.textBaseline = "top";
  for (const frac of [0, 0.25, 0.5, 0.75, 1]) {
    const tx = innerX + frac * innerW;
    ctx.fillStyle = pal.border;
    ctx.fillRect(tx, rulerY - 2, 1, 3);
    ctx.fillStyle = pal.textMuted;
    ctx.textAlign = frac === 0 ? "left" : frac === 1 ? "right" : "center";
    ctx.fillText(`L${Math.max(1, Math.round(1 + frac * (maxLine - 1)))}`, tx, rulerY + 2);
  }
}

/**
 * Paint static Codebase Karyotype base layer onto the cached offscreen canvas.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {KaryotypeLayout} L
 * @param {import("./terrain-layout.js").PlatePalette & { dnaColors?: Record<number, string> }} pal
 */
export function paintKaryotypeBase(ctx, L, pal) {
  const dna = pal.dnaColors ?? {};
  const dnaColor = (/** @type {number} */ code) => dna[code] ?? pal.link;

  ctx.fillStyle = pal.bg;
  ctx.fillRect(0, 0, L.w, L.h);

  if (!L.tracks.length) {
    ctx.fillStyle = pal.surface;
    ctx.fillRect(12, 12, L.w - 24, L.h - 24);
    ctx.strokeStyle = pal.border;
    ctx.strokeRect(12.5, 12.5, L.w - 25, L.h - 25);
    ctx.fillStyle = pal.textMuted;
    ctx.font = `500 12px ${pal.fontSans}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("No analyzed files available for the Karyotype view.", L.w * 0.5, L.h * 0.5);
    return;
  }

  // Header caption & 5-code Symbol-DNA legend.
  ctx.fillStyle = pal.textMuted;
  ctx.font = `600 11px ${pal.fontSans}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(
    `CODEBASE KARYOTYPE · ${L.tracks.length} TRACKS · ${L.bands.length} FILE LOCI`,
    10,
    6,
  );

  let lx = L.w - 10;
  for (let i = DNA_LEGEND.length - 1; i >= 0; i -= 1) {
    const item = DNA_LEGEND[i];
    const tw = item.label.length * 6.5 + 18;
    lx -= tw;
    if (lx < L.w * 0.45) {
      break;
    }
    ctx.fillStyle = dnaColor(item.code);
    ctx.fillRect(lx, 8, 8, 8);
    ctx.fillStyle = pal.textMuted;
    ctx.font = `500 10.5px ${pal.fontSans}`;
    ctx.textAlign = "left";
    ctx.fillText(item.label, lx + 11, 6);
  }

  // Subdirectory chromosome tracks.
  for (const t of L.tracks) {
    // Track label column.
    ctx.fillStyle = pal.link;
    ctx.fillRect(10, t.bandY, 3, t.bandH);
    ctx.save();
    ctx.beginPath();
    ctx.rect(16, t.bandY, t.labelW - 8, t.bandH + 4);
    ctx.clip();
    ctx.fillStyle = pal.text;
    ctx.font = `600 11px ${pal.fontSans}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(t.label, 16, t.bandY + 1);
    if (t.bandH >= 24) {
      ctx.fillStyle = pal.textMuted;
      ctx.font = `400 10px ${pal.fontSans}`;
      ctx.fillText(`${t.fileCount}f · ${formatCount(t.loc)} SLOC`, 16, t.bandY + 14);
    }
    ctx.restore();

    // Coupling spark ridge above the track (`in` filled area + `out` line).
    const baseY = t.ridgeY + t.ridgeH;
    ctx.fillStyle = pal.borderSubtle;
    ctx.fillRect(t.trackX, baseY, t.trackW, 1);
    if (t.bands.length) {
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(t.trackX, baseY);
      for (const b of t.bands) {
        ctx.lineTo(b.cx, baseY - (b.file.inDegree / L.maxCoupling) * Math.max(3, t.ridgeH - 1));
      }
      ctx.lineTo(t.trackX + t.trackW, baseY);
      ctx.closePath();
      ctx.fillStyle = pal.upstream;
      ctx.globalAlpha = pal.isDark ? 0.24 : 0.16;
      ctx.fill();
      ctx.globalAlpha = 0.78;
      ctx.strokeStyle = pal.upstream;
      ctx.lineWidth = 0.9;
      ctx.stroke();

      ctx.beginPath();
      for (let i = 0; i < t.bands.length; i += 1) {
        const b = t.bands[i];
        const yh = baseY - (b.file.outDegree / L.maxCoupling) * Math.max(3, t.ridgeH - 1);
        if (i === 0) {
          ctx.moveTo(b.cx, yh);
        } else {
          ctx.lineTo(b.cx, yh);
        }
      }
      ctx.strokeStyle = pal.cycle;
      ctx.globalAlpha = 0.8;
      ctx.lineWidth = 0.9;
      ctx.stroke();
      ctx.restore();
    }

    // Track box + file loci bands.
    ctx.fillStyle = pal.surface;
    ctx.fillRect(t.trackX, t.bandY, t.trackW, t.bandH);
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 0.9;
    ctx.strokeRect(t.trackX + 0.5, t.bandY + 0.5, t.trackW - 1, t.bandH - 1);

    for (const b of t.bands) {
      const axisCol = pal.fileColor(b.file.fileType);
      const hasBar = b.file.barcode.length > 0 && b.file.barcode.some((v) => v > 0);
      ctx.save();
      if (!b.file.matched) {
        ctx.globalAlpha = 0.2;
      }
      if (hasBar) {
        const sw = b.w / b.file.barcode.length;
        for (let k = 0; k < b.file.barcode.length; k += 1) {
          const code = b.file.barcode[k];
          ctx.fillStyle = code ? dnaColor(code) : pal.borderSubtle;
          ctx.fillRect(b.x + k * sw, b.y + 2.5, Math.max(0.8, sw), Math.max(1, b.h - 3));
        }
      } else {
        ctx.fillStyle = axisCol;
        ctx.globalAlpha = (b.file.matched ? 1 : 0.2) * (pal.isDark ? 0.58 : 0.48);
        ctx.fillRect(b.x, b.y + 2.5, b.w, Math.max(1, b.h - 3));
      }
      ctx.globalAlpha = b.file.matched ? 1 : 0.25;
      ctx.fillStyle = axisCol;
      ctx.fillRect(b.x, b.y, b.w, 2.5);
      ctx.fillStyle = pal.bg;
      ctx.fillRect(b.x + b.w - 0.8, b.y, 0.8, b.h);

      if (b.w >= 54 && b.h >= 18) {
        ctx.fillStyle = pal.surface;
        ctx.globalAlpha = 0.88;
        ctx.fillRect(b.x + 1, b.y + b.h - 14, b.w - 2, 13);
        ctx.globalAlpha = 1;
        ctx.beginPath();
        ctx.rect(b.x + 2, b.y + b.h - 14, b.w - 4, 13);
        ctx.clip();
        ctx.fillStyle = pal.text;
        ctx.font = `500 10px ${pal.fontSans}`;
        ctx.textAlign = "left";
        ctx.textBaseline = "top";
        ctx.fillText(b.file.name, b.x + 3, b.y + b.h - 13);
      }
      ctx.restore();
    }
  }

  L.activeStripFile = L.defaultFile;
  L.activeStripBlocks = L.defaultBlocks;
  paintMicroLocusStrip(ctx, L, L.defaultFile, L.defaultBlocks, null, pal);
}

/**
 * Paint hover synteny arcs + updated Micro-Locus strip (with sticky active file so users
 * can move the pointer down into the strip and click any symbol block to open `#Lstart-Lend`).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {KaryotypeLayout} L
 * @param {{ type: string, file?: KaryoFile, symbol?: KaryoSymbol } | null} hover
 * @param {import("./terrain-layout.js").PlatePalette & { dnaColors?: Record<number, string> }} pal
 */
export function paintKaryotypeOverlay(ctx, L, hover, pal) {
  if (!L.tracks.length) {
    return;
  }
  const hovFile = hover?.file ?? null;
  if (hovFile) {
    if (L.activeStripFile !== hovFile) {
      L.activeStripFile = hovFile;
      L.activeStripBlocks = computeLocusBlocks(hovFile, L.strip);
    }
  }
  const activeFile = L.activeStripFile ?? L.defaultFile;
  const activeBlocks = L.activeStripBlocks ?? L.defaultBlocks;
  const activeBand = activeFile ? (L.bandByPath.get(activeFile.path) ?? null) : null;

  if (activeBand && hovFile) {
    // Draw cross-track synteny arcs for incoming and outgoing edges.
    /** @param {Array<{ otherPath: string, inCycle: boolean, isOut: boolean }>} list */
    const drawArcs = (list) => {
      for (const item of list.slice(0, 24)) {
        const other = L.bandByPath.get(item.otherPath);
        if (!other) {
          continue;
        }
        const col = item.inCycle ? pal.cycle : item.isOut ? pal.downstream : pal.upstream;
        const src = item.isOut ? activeBand : other;
        const dst = item.isOut ? other : activeBand;
        const dx = dst.cx - src.cx;
        const dy = dst.cy - src.cy;
        const len = Math.hypot(dx, dy) || 1;
        const bend = other.trackIdx !== activeBand.trackIdx ? (item.isOut ? 0.2 : -0.2) : -0.3;
        const off = clamp(len * bend, -52, 52);
        const mx = (src.cx + dst.cx) * 0.5 - (dy / len) * off;
        const my = (src.cy + dst.cy) * 0.5 + (dx / len) * off;
        ctx.save();
        if (item.inCycle) {
          ctx.setLineDash([4, 3]);
        }
        ctx.strokeStyle = col;
        ctx.globalAlpha = 0.85;
        ctx.lineWidth = item.inCycle ? 1.8 : 1.3;
        ctx.beginPath();
        ctx.moveTo(src.cx, src.cy);
        ctx.quadraticCurveTo(mx, my, dst.cx, dst.cy);
        ctx.stroke();

        ctx.setLineDash([]);
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.4;
        ctx.strokeRect(other.x - 0.5, other.y - 0.5, other.w + 1, other.h + 1);
        ctx.restore();
      }
    };

    const inList = (L.inEdgesByPath.get(activeBand.file.path) ?? []).map((e) => ({
      otherPath: e.source,
      inCycle: e.inCycle,
      isOut: false,
    }));
    const outList = (L.outEdgesByPath.get(activeBand.file.path) ?? []).map((e) => ({
      otherPath: e.target,
      inCycle: e.inCycle,
      isOut: true,
    }));
    drawArcs(inList);
    drawArcs(outList);

    ctx.save();
    ctx.strokeStyle = pal.link;
    ctx.lineWidth = 2;
    ctx.strokeRect(activeBand.x - 1, activeBand.y - 1, activeBand.w + 2, activeBand.h + 2);
    ctx.restore();
  }

  const hovSym = hover?.type === "symbol" ? (hover.symbol ?? null) : null;
  if (activeFile && (hovFile || activeFile !== L.defaultFile)) {
    paintMicroLocusStrip(ctx, L, activeFile, activeBlocks, hovSym, pal);
  }
}

/**
 * Hit-test Micro-Locus symbol blocks (returning `#Lstart-Lend` target) and chromosome
 * file bands at CSS coordinates `(x, y)`.
 *
 * @param {KaryotypeLayout} L
 * @param {number} x
 * @param {number} y
 */
export function hitTestKaryotype(L, x, y) {
  if (!L || !Number.isFinite(x) || !Number.isFinite(y)) {
    return null;
  }
  const st = L.strip;
  if (x >= st.x && x <= st.x + st.w && y >= st.y && y <= st.y + st.h) {
    const activeFile = L.activeStripFile ?? L.defaultFile;
    const blocks = L.activeStripBlocks ?? L.defaultBlocks;
    if (activeFile && blocks) {
      for (const b of blocks) {
        if (x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h) {
          return {
            type: /** @type {const} */ ("symbol"),
            id: `sym:${activeFile.path}:${b.symbol.name}:${b.symbol.startLine}`,
            file: activeFile,
            symbol: b.symbol,
            servedPath: activeFile.servedPath,
            line: b.symbol.startLine,
            endLine: b.symbol.endLine,
            rect: b.rect,
          };
        }
      }
    }
    return null;
  }

  for (const b of L.bands) {
    if (x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h) {
      return {
        type: /** @type {const} */ ("file"),
        id: `file:${b.file.path}`,
        file: b.file,
        band: b,
        servedPath: b.file.servedPath,
        rect: b.rect,
      };
    }
  }
  return null;
}

/**
 * Build calm escaped tooltip HTML for a hovered Karyotype file band or Micro-Locus symbol.
 *
 * @param {{ type: string, file: KaryoFile, symbol?: KaryoSymbol }} hit
 * @param {(s: string) => string} esc
 */
export function karyotypeTooltipHtml(hit, esc) {
  if (hit.type === "symbol" && hit.symbol) {
    const s = hit.symbol;
    const span = s.endLine > s.startLine ? `L${s.startLine}–L${s.endLine}` : `L${s.startLine}`;
    return (
      `<div class="tip-name">${esc(s.name)} (${esc(s.kind)})</div>` +
      `<div class="tip-detail">${esc(hit.file.path)} · ${esc(span)} — click to open in Source</div>`
    );
  }
  const f = hit.file;
  return (
    `<div class="tip-name">${esc(f.path)}</div>` +
    `<div class="tip-detail">${esc(f.fileType)} · ${esc(formatCount(f.codeLines))} SLOC · ${f.symbolCount} symbols</div>` +
    `<div class="tip-detail">${f.inDegree} in · ${f.outDegree} out</div>`
  );
}
