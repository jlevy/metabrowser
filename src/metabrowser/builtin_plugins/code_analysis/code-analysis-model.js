// Pure, browserless state and data-projection model for the Code Analysis folder tab.
//
// Owns default control choices (`ignored: "exclude"`, apparent byte sizes, modified time),
// query-parameter assembly for `/api/plugin/code-analysis/report` and `/graph`, sorting and
// cross-filtering, KPI ribbon derivation, and row projections for all 11 `fdu.report/14`
// views. Runs in Node without a DOM via `tests/dom/code-analysis-view-session.js`.

/** @typedef {"exclude" | "include"} IgnoredMode */
/** @typedef {"languages" | "families" | "types" | "extensions"} ClassificationTab */
/** @typedef {"largest" | "recent"} FilesTab */
/** @typedef {"terrain" | "bowtie" | "karyotype"} VizMode */
/** @typedef {{ key: string, dir: "asc" | "desc" }} TableSort */

/**
 * @typedef {{
 *   ignored: IgnoredMode,
 *   classificationTab: ClassificationTab,
 *   filesTab: FilesTab,
 *   vizMode: VizMode,
 *   filterLanguage: string | null,
 *   filterDir: string | null,
 *   diagnosticsOpen: boolean,
 *   sortBy: Record<string, TableSort>,
 * }} CodeAnalysisState
 */

/** @type {Readonly<CodeAnalysisState>} */
export const DEFAULT_STATE = Object.freeze({
  ignored: "exclude",
  classificationTab: "languages",
  filesTab: "largest",
  vizMode: "terrain",
  filterLanguage: null,
  filterDir: null,
  diagnosticsOpen: false,
  sortBy: Object.freeze({}),
});

/** Fixed UI size & time bases matching Metabrowser Files, Overview, and Treemap. */
export const UI_SIZE_MODE = "apparent";
export const UI_TIME_MODE = "modified";

/** @type {ReadonlyArray<{ value: ClassificationTab, label: string }>} */
export const CLASSIFICATION_TABS = Object.freeze([
  Object.freeze({ value: "languages", label: "Languages" }),
  Object.freeze({ value: "families", label: "Families" }),
  Object.freeze({ value: "types", label: "Types" }),
  Object.freeze({ value: "extensions", label: "Extensions" }),
]);

/** @type {ReadonlyArray<{ value: FilesTab, label: string }>} */
export const FILES_TABS = Object.freeze([
  Object.freeze({ value: "largest", label: "Largest" }),
  Object.freeze({ value: "recent", label: "Recent" }),
]);

/** @returns {CodeAnalysisState} */
export function createInitialState() {
  return {
    ignored: DEFAULT_STATE.ignored,
    classificationTab: DEFAULT_STATE.classificationTab,
    filesTab: DEFAULT_STATE.filesTab,
    vizMode: DEFAULT_STATE.vizMode,
    filterLanguage: null,
    filterDir: null,
    diagnosticsOpen: false,
    sortBy: {},
  };
}

/**
 * Return a copy of *state* with *patch* applied cleanly.
 *
 * @param {CodeAnalysisState} state
 * @param {Partial<CodeAnalysisState>} patch
 * @returns {CodeAnalysisState}
 */
export function withControl(state, patch) {
  return {
    ...state,
    ...patch,
    sortBy: patch.sortBy ? { ...patch.sortBy } : { ...state.sortBy },
  };
}

/**
 * Toggle or switch sort column for one breakdown table.
 *
 * @param {CodeAnalysisState} state
 * @param {string} tableId
 * @param {string} key
 * @param {"asc" | "desc"} [defaultDir]
 * @returns {CodeAnalysisState}
 */
export function withTableSort(state, tableId, key, defaultDir = "desc") {
  const prev = state.sortBy[tableId];
  /** @type {"asc" | "desc"} */
  const nextDir = prev && prev.key === key ? (prev.dir === "desc" ? "asc" : "desc") : defaultDir;
  return {
    ...state,
    sortBy: {
      ...state.sortBy,
      [tableId]: { key, dir: nextDir },
    },
  };
}

/**
 * Toggle a language cross-filter (clicking the active language clears it).
 *
 * @param {CodeAnalysisState} state
 * @param {string | null} language
 * @returns {CodeAnalysisState}
 */
export function withLanguageFilter(state, language) {
  const next = language && state.filterLanguage === language ? null : language || null;
  return withControl(state, { filterLanguage: next });
}

/**
 * Toggle a directory cross-filter (clicking the active directory clears it).
 *
 * @param {CodeAnalysisState} state
 * @param {string | null} dir
 * @returns {CodeAnalysisState}
 */
export function withDirFilter(state, dir) {
  const next = dir !== null && state.filterDir === dir ? null : dir;
  return withControl(state, { filterDir: next });
}

/**
 * Normalize a folder context path for plugin route query parameters.
 *
 * @param {string | null | undefined} path
 * @returns {string}
 */
export function normalizeFolderPath(path) {
  const trimmed = String(path ?? "").replace(/^\/+|\/+$/g, "");
  return trimmed === "." ? "" : trimmed;
}

/**
 * Build query parameters for `GET /api/plugin/code-analysis/report`.
 *
 * @param {string | null | undefined} path
 * @param {CodeAnalysisState} state
 * @param {{ includeFiles?: boolean, fresh?: boolean }} [opts]
 * @returns {Record<string, string>}
 */
export function reportParams(path, state, opts = {}) {
  /** @type {Record<string, string>} */
  const params = {
    path: normalizeFolderPath(path),
    ignored: state.ignored,
    size: UI_SIZE_MODE,
    time: UI_TIME_MODE,
    include_files: opts.includeFiles ? "1" : "0",
  };
  if (opts.fresh) {
    params.fresh = "1";
  }
  return params;
}

/**
 * Build query parameters for `GET /api/plugin/code-analysis/graph`.
 *
 * @param {string | null | undefined} path
 * @param {CodeAnalysisState} state
 * @param {{ fresh?: boolean }} [opts]
 * @returns {Record<string, string>}
 */
export function graphParams(path, state, opts = {}) {
  /** @type {Record<string, string>} */
  const params = {
    path: normalizeFolderPath(path),
    ignored: state.ignored,
  };
  if (opts.fresh) {
    params.fresh = "1";
  }
  return params;
}

/**
 * @param {unknown} value
 * @returns {number}
 */
function num(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/**
 * @param {unknown} value
 * @returns {number | null}
 */
function optNum(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/**
 * @param {unknown} value
 * @returns {Record<string, any> | null}
 */
function rec(value) {
  return value && typeof value === "object" && !Array.isArray(value)
    ? /** @type {Record<string, any>} */ (value)
    : null;
}

/**
 * @param {string} base
 * @param {string} rel
 * @returns {string}
 */
export function joinServedPath(base, rel) {
  const cleanBase = normalizeFolderPath(base);
  const cleanRel = String(rel || "").replace(/^\/+|\/+$/g, "");
  if (!cleanBase) {
    return cleanRel;
  }
  if (!cleanRel) {
    return cleanBase;
  }
  return `${cleanBase}/${cleanRel}`;
}

/** @param {number | null | undefined} value */
export function formatCount(value) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return String(Math.round(value)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {number | null | undefined} bytes */
export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) {
    return "—";
  }
  if (bytes < 1024) {
    return `${Math.round(bytes)} B`;
  }
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value >= 100 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`;
}

/**
 * @param {number | null | undefined} ratio Fraction in `[0, 1]`.
 */
export function formatPercent(ratio) {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) {
    return "—";
  }
  const pct = ratio * 100;
  if (pct === 0) {
    return "0%";
  }
  if (pct < 0.1) {
    return "<0.1%";
  }
  return `${pct >= 10 ? pct.toFixed(1) : pct.toFixed(1)}%`;
}

/**
 * @param {number | null | undefined} seconds
 */
export function formatAgeSeconds(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return "—";
  }
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) {
    return `${s}s`;
  }
  if (s < 3600) {
    return `${Math.floor(s / 60)}m`;
  }
  if (s < 86400) {
    return `${Math.floor(s / 3600)}h`;
  }
  const days = Math.floor(s / 86400);
  if (days < 30) {
    return `${days}d`;
  }
  if (days < 365) {
    return `${Math.floor(days / 30.44)}mo`;
  }
  return `${Math.floor(days / 365.25)}y`;
}

/**
 * Sort *rows* stably by *sort* specification.
 *
 * @template {Record<string, any>} T
 * @param {ReadonlyArray<T>} rows
 * @param {TableSort | undefined} sort
 * @returns {T[]}
 */
export function sortRows(rows, sort) {
  const out = [...rows];
  if (!sort) {
    return out;
  }
  const factor = sort.dir === "asc" ? 1 : -1;
  out.sort((a, b) => {
    const av = a[sort.key];
    const bv = b[sort.key];
    if (av === bv) {
      return 0;
    }
    if (av === null || av === undefined) {
      return 1;
    }
    if (bv === null || bv === undefined) {
      return -1;
    }
    if (typeof av === "number" && typeof bv === "number") {
      return (av - bv) * factor;
    }
    return String(av).localeCompare(String(bv)) * factor;
  });
  return out;
}

/**
 * Read apparent byte size from an `fdu.report/14` row (matching Files, Overview, and Treemap).
 *
 * @param {Record<string, any> | null} row
 * @returns {number}
 */
export function pickSize(row) {
  if (!row) {
    return 0;
  }
  return num(row.bytes ?? row.allocated ?? row.allocated_bytes);
}

/**
 * Extract share ratio `[0, 1]` from an `fdu.report/14` `{ numerator, denominator }` pair.
 *
 * @param {unknown} shareObj
 * @param {number} fallbackValue
 * @param {number} fallbackTotal
 * @returns {number}
 */
function ratioFromShare(shareObj, fallbackValue, fallbackTotal) {
  const s = rec(shareObj);
  if (s && typeof s.numerator === "number" && typeof s.denominator === "number") {
    return s.denominator > 0 ? s.numerator / s.denominator : 0;
  }
  return fallbackTotal > 0 ? fallbackValue / fallbackTotal : 0;
}

/**
 * Build the 4 Band-1 KPI ribbon cards from `/report` and optional `/graph`.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {CodeAnalysisState} state
 */
export function buildKpiCards(report, graph, state) {
  const views = rec(report?.views);
  const summary = rec(rec(views?.summary)?.summary);
  const code = rec(rec(views?.code)?.code);
  const codeSelected = rec(code?.selected);
  const docsTotal = rec(rec(rec(views?.documents)?.metrics)?.total);
  const docsMetrics = rec(docsTotal?.metrics);
  const docsPages = rec(docsTotal?.pages);
  const graphTotals = rec(graph?.totals);

  const codeLines = num(codeSelected?.code_lines);
  const commentLines = num(codeSelected?.comment_lines);
  const blankLines = num(codeSelected?.blank_lines);
  const analyzedLangs = num(code?.analyzed_languages);

  const filesCount = num(summary?.files ?? report?.selected?.files);
  const dirsCount = num(summary?.dirs ?? report?.selected?.dirs);
  const sizeBytes = pickSize(summary ?? rec(report?.selected));
  const ignoredSummary = rec(summary?.ignored);
  const ignoredFiles = num(ignoredSummary?.files);
  const ignoredLabel =
    state.ignored === "exclude" ? "gitignored excluded" : `${formatCount(ignoredFiles)} gitignored`;

  const docWords = num(docsMetrics?.document_words);
  const docPages = optNum(docsPages?.pages);
  const docFiles = num(docsTotal?.files);

  const symbols = optNum(graphTotals?.symbols);
  const edges = optNum(graphTotals?.edges);
  const cycles = optNum(graphTotals?.cycles);

  return [
    {
      id: "sloc",
      label: "Source lines",
      value: formatCount(codeLines),
      detail: `${formatCount(commentLines)} comments · ${formatCount(blankLines)} blank · ${formatCount(analyzedLangs)} ${analyzedLangs === 1 ? "language" : "languages"}`,
      warningText: null,
      tone: "neutral",
    },
    {
      id: "files",
      label: "Files & size",
      value: `${formatCount(filesCount)} ${filesCount === 1 ? "file" : "files"}`,
      detail: `${formatBytes(sizeBytes)} · ${formatCount(dirsCount)} ${dirsCount === 1 ? "dir" : "dirs"} · ${ignoredLabel}`,
      warningText: null,
      tone: "neutral",
    },
    {
      id: "docs",
      label: "Prose & docs",
      value:
        docWords > 0 ? `${formatCount(docWords)} ${docWords === 1 ? "word" : "words"}` : "0 words",
      detail:
        docFiles > 0 && docPages !== null
          ? `${docPages.toFixed(1)} pages · ${formatCount(docFiles)} ${docFiles === 1 ? "doc file" : "doc files"}`
          : "No prose documents in selection",
      warningText: null,
      tone: "neutral",
    },
    {
      id: "graph",
      label: "Code structure",
      value:
        symbols !== null ? `${formatCount(symbols)} ${symbols === 1 ? "symbol" : "symbols"}` : "—",
      detail:
        edges !== null && cycles !== null
          ? `${formatCount(edges)} internal ${edges === 1 ? "dep" : "deps"} · ${formatCount(cycles)} ${cycles === 1 ? "cycle" : "cycles"}`
          : "Graph not loaded",
      warningText:
        cycles !== null && cycles > 0
          ? `${formatCount(cycles)} ${cycles === 1 ? "cycle" : "cycles"}`
          : null,
      tone: cycles !== null && cycles > 0 ? "warning" : "neutral",
    },
  ];
}

/**
 * Project `views.code` rows for the Code by Language table.
 *
/**
 * Map `fdu` lowercase type/language identifiers whose names differ from Metabrowser's
 * canonical `FILE_TYPE_REGISTRY` family IDs so Code tab colors match Folder Overview and
 * Treemap 1-for-1 (`docs/design-system.md`, "File-Type Colors").
 *
 * @type {Readonly<Record<string, string>>}
 */
const FDU_TO_METABROWSER_FAMILY = Object.freeze({
  c: "c-cpp",
  cpp: "c-cpp",
  "c++": "c-cpp",
  objc: "c-cpp",
  "objective-c": "c-cpp",
  header: "c-cpp",
  "c#": "csharp",
  text: "plain-text",
  plain: "plain-text",
  plaintext: "plain-text",
  txt: "plain-text",
  rst: "restructured-text",
  restructuredtext: "restructured-text",
  rtf: "rich-text",
  odt: "open-document",
  opendocument: "open-document",
  csv: "delimited-text",
  tsv: "delimited-text",
  psv: "delimited-text",
  proto: "protocol-buffers",
  protobuf: "protocol-buffers",
  archive: "archives",
  image: "images",
  svg: "images",
  video: "videos",
  font: "fonts",
  log: "log-files",
  jsonl: "log-files",
  ndjson: "log-files",
  jsx: "javascript",
  tsx: "typescript",
  scss: "css",
  sass: "css",
  less: "css",
  bash: "shell",
  zsh: "shell",
  sh: "shell",
  fish: "shell",
  yml: "yaml",
  lean4: "lean",
});

/** Broad category or unknown buckets stay neutral (`--mb-distribution-other`). */
const NEUTRAL_DISTRIBUTION_KEYS = new Set([
  "",
  "unknown",
  "other",
  "binary",
  "(none)",
  "code",
  "prose",
  "data",
  "markup",
]);

/**
 * Resolve an `fdu` language, file type, or extension identifier to the exact canonical
 * Metabrowser distribution key (`"family:<id>"`, extension key, or `""` for neutral
 * Other) so Code tab swatches, bars, and Canvas2D plates share Folder Overview's colors.
 *
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @param {unknown} rawKey
 * @returns {string}
 */
export function resolveDistributionKey(mb, rawKey) {
  const k = String(rawKey ?? "")
    .trim()
    .toLowerCase();
  if (NEUTRAL_DISTRIBUTION_KEYS.has(k)) {
    return "";
  }
  if (k.startsWith("family:")) {
    return k;
  }
  const ft = mb?.fileTypes;
  if (k.startsWith("unknown:.")) {
    const ext = k.slice("unknown:".length);
    const mapped =
      typeof ft?.distributionKeyForExtension === "function"
        ? ft.distributionKeyForExtension(ext)
        : "";
    return typeof mapped === "string" && mapped.startsWith("family:") ? mapped : "";
  }
  if (k.startsWith(".")) {
    if (typeof ft?.distributionKeyForExtension === "function") {
      return ft.distributionKeyForExtension(k) || "";
    }
    return k;
  }
  const alias = FDU_TO_METABROWSER_FAMILY[k] ?? k;
  const families = ft?.families;
  if (Array.isArray(families) && families.length > 0) {
    for (const fam of families) {
      if (fam?.id === alias || (typeof fam?.label === "string" && fam.label.toLowerCase() === k)) {
        return `family:${fam.id}`;
      }
    }
    return k;
  }
  return `family:${alias}`;
}

/**
 * Resolve a `{ key, light, dark }` entry from Metabrowser's shared file-type taxonomy,
 * returning `null` for neutral buckets (`""`).
 *
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @param {unknown} rawKey
 * @returns {{ key: string, light: string, dark: string } | null}
 */
export function resolveDistributionColorEntry(mb, rawKey) {
  const canonicalKey = resolveDistributionKey(mb, rawKey);
  if (!canonicalKey) {
    return null;
  }
  const fn = mb?.fileTypes?.distributionColor;
  if (typeof fn !== "function") {
    return null;
  }
  const entry = fn(canonicalKey);
  if (
    entry &&
    typeof entry === "object" &&
    typeof entry.light === "string" &&
    typeof entry.dark === "string"
  ) {
    return { key: canonicalKey, light: entry.light, dark: entry.dark };
  }
  return null;
}

/**
 * Extract nonzero detection flag counts (`generated`, `vendored`, `documentation`) from
 * an `fdu.report/14` row or classification object.
 *
 * @param {Record<string, any> | null} rawFlags
 * @returns {string[]}
 */
function formatFlagParts(rawFlags) {
  if (!rawFlags) {
    return [];
  }
  /** @type {string[]} */
  const parts = [];
  for (const [flagKey, label] of [
    ["generated", "generated"],
    ["vendored", "vendored"],
    ["documentation", "documentation"],
  ]) {
    const v = rawFlags[flagKey];
    if (typeof v === "number" && v > 0) {
      parts.push(`${formatCount(v)} ${label}`);
    } else if (v === true) {
      parts.push(label);
    }
  }
  return parts;
}

/**
 * @typedef {{
 *   title: string,
 *   lines: string[],
 *   actionHint?: string | null,
 * }} RowDetailPopover
 */

/**
 * Project `views.code` rows for the Code by Language table.
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildCodeLanguageRows(report, state) {
  const code = rec(rec(rec(report?.views)?.code)?.code);
  const selected = rec(code?.selected);
  const totalCode = num(selected?.code_lines);
  const rawLangs = Array.isArray(code?.languages) ? code.languages : [];

  const rows = rawLangs.map((entry) => {
    const r = rec(entry) ?? {};
    const sel = rec(r.selected) ?? {};
    const codeLines = num(sel.code_lines);
    const commentLines = num(sel.comment_lines);
    const blankLines = num(sel.blank_lines);
    const totalLines = codeLines + commentLines + blankLines;
    return {
      language: String(r.language ?? "unknown"),
      sourceFiles: num(sel.source_files),
      analyzedFiles: num(sel.analyzed_files),
      missingRecords: num(sel.missing_records),
      codeLines,
      commentLines,
      blankLines,
      totalLines,
      commentRatio: totalLines > 0 ? commentLines / totalLines : 0,
      blankRatio: totalLines > 0 ? blankLines / totalLines : 0,
      share: ratioFromShare(r.share, codeLines, totalCode),
    };
  });

  const sorted = sortRows(rows, state.sortBy.code ?? { key: "codeLines", dir: "desc" });
  return {
    rows: sorted,
    total: {
      sourceFiles: num(selected?.source_files),
      analyzedFiles: num(selected?.analyzed_files),
      codeLines: totalCode,
      commentLines: num(selected?.comment_lines),
      blankLines: num(selected?.blank_lines),
    },
  };
}

/**
 * Build rich analytics popover lines for a **Code by Language** row by joining
 * `views.code`, `views.languages` (size + detection flags), and `graph.files` (symbols,
 * cycles, top hotspot). Always returns extra analytics beyond the visible columns.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {ReturnType<typeof buildCodeLanguageRows>["rows"][number]} row
 * @param {boolean} isFiltered
 * @returns {RowDetailPopover}
 */
export function buildLanguageDetail(report, graph, row, isFiltered) {
  /** @type {string[]} */
  const lines = [];
  const avgSloc = row.sourceFiles > 0 ? Math.round(row.codeLines / row.sourceFiles) : 0;
  lines.push(
    `${formatCount(row.totalLines)} total lines · ${formatPercent(row.commentRatio)} comments · ${formatPercent(row.blankRatio)} blank · ~${formatCount(avgSloc)} SLOC/file`,
  );
  if (row.analyzedFiles !== row.sourceFiles || row.missingRecords > 0) {
    const missing =
      row.missingRecords > 0 ? ` · ${formatCount(row.missingRecords)} missing records` : "";
    lines.push(
      `${formatCount(row.analyzedFiles)} of ${formatCount(row.sourceFiles)} source files analyzed${missing}`,
    );
  }

  // Enrich with size & detection flags from `views.languages`.
  const rawLangMetrics = rec(rec(rec(report?.views)?.languages)?.metrics)?.rows;
  if (Array.isArray(rawLangMetrics)) {
    const match = rawLangMetrics.find((item) => rec(item)?.id === row.language);
    const r = rec(match);
    if (r) {
      const bytes = pickSize(r);
      const flags = formatFlagParts(rec(rec(r.detection)?.flags));
      const sizeParts = bytes > 0 ? [formatBytes(bytes)] : [];
      if (flags.length) {
        sizeParts.push(flags.join(" · "));
      }
      if (sizeParts.length) {
        lines.push(sizeParts.join(" · "));
      }
    }
  }

  // Enrich with code-structure graph analytics for this language when loaded.
  const graphFiles = Array.isArray(graph?.files) ? graph.files : [];
  if (graphFiles.length) {
    let langFiles = 0;
    let symbols = 0;
    let cycleFiles = 0;
    /** @type {{ path: string, blast: number, coupling: number, sloc: number } | null} */
    let topFile = null;
    for (const raw of graphFiles) {
      const gf = rec(raw);
      if (!gf || String(gf.language ?? "") !== row.language) {
        continue;
      }
      langFiles += 1;
      symbols += num(gf.symbol_count);
      if (typeof gf.scc_id === "number") {
        cycleFiles += 1;
      }
      const blast = num(gf.blast_radius);
      const coupling = num(gf.coupling ?? num(gf.in_degree) + num(gf.out_degree));
      const sloc = num(gf.code_lines);
      if (
        !topFile ||
        blast > topFile.blast ||
        (blast === topFile.blast && coupling > topFile.coupling) ||
        (blast === topFile.blast && coupling === topFile.coupling && sloc > topFile.sloc)
      ) {
        topFile = { path: String(gf.path ?? ""), blast, coupling, sloc };
      }
    }
    if (langFiles > 0) {
      const cyclePart = cycleFiles > 0 ? ` · ${formatCount(cycleFiles)} in cycles` : "";
      lines.push(
        `Graph: ${formatCount(langFiles)} ${langFiles === 1 ? "file" : "files"} · ${formatCount(symbols)} ${symbols === 1 ? "symbol" : "symbols"}${cyclePart}`,
      );
      if (topFile?.path) {
        const topMetric =
          topFile.blast > 0
            ? `blast ${formatCount(topFile.blast)}`
            : topFile.coupling > 0
              ? `coupling ${formatCount(topFile.coupling)}`
              : `${formatCount(topFile.sloc)} SLOC`;
        lines.push(`Top hotspot: ${topFile.path} (${topMetric})`);
      }
    }
  }

  return {
    title: `${row.language} · ${formatPercent(row.share)} of code`,
    lines,
    actionHint: isFiltered
      ? "Click row to clear language filter"
      : "Click row to filter visualizations and files",
  };
}

/**
 * Project `views.documents` rows for the Documents table.
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildDocumentRows(report, state) {
  const metrics = rec(rec(rec(report?.views)?.documents)?.metrics);
  const total = rec(metrics?.total);
  const totalWords = num(rec(total?.metrics)?.document_words);
  const rawRows = Array.isArray(metrics?.rows) ? metrics.rows : [];

  const rows = rawRows.map((entry) => {
    const r = rec(entry) ?? {};
    const m = rec(r.metrics) ?? {};
    const p = rec(r.pages) ?? {};
    const words = num(m.document_words);
    return {
      id: String(r.id ?? "unknown"),
      family: String(r.family ?? "prose"),
      files: num(r.files),
      size: pickSize(r),
      words,
      paragraphs: num(m.paragraphs),
      pages: optNum(p.pages) ?? 0,
      share: ratioFromShare(r.share, words, totalWords),
      physicalLines: optNum(m.physical_lines),
      nonblankLines: optNum(m.nonblank_lines),
      rawWords: optNum(m.raw_words),
      flags: formatFlagParts(rec(rec(r.detection)?.flags)),
    };
  });

  return {
    rows: sortRows(rows, state.sortBy.documents ?? { key: "words", dir: "desc" }),
    totalWords,
    totalPages: optNum(rec(total?.pages)?.pages) ?? 0,
    totalFiles: num(total?.files),
  };
}

/**
 * Build extra document analytics popover lines when `fdu` supplied fields beyond the
 * table columns; returns `null` when nothing extra exists so the row stays static.
 *
 * @param {ReturnType<typeof buildDocumentRows>["rows"][number]} row
 * @returns {RowDetailPopover | null}
 */
export function buildDocumentDetail(row) {
  /** @type {string[]} */
  const lines = [];
  if (row.physicalLines !== null && row.physicalLines > 0) {
    const nonblank =
      row.nonblankLines !== null ? ` (${formatCount(row.nonblankLines)} non-blank)` : "";
    lines.push(`${formatCount(row.physicalLines)} physical lines${nonblank}`);
  }
  if (row.rawWords !== null && row.rawWords > row.words && row.words > 0) {
    lines.push(
      `${formatCount(row.rawWords)} raw words · ${formatCount(row.words)} visible prose words`,
    );
  }
  if (row.files > 1 && row.words > 0) {
    const avgWords = Math.round(row.words / row.files);
    lines.push(`~${formatCount(avgWords)} words/file · ${formatPercent(row.share)} of prose`);
  }
  if (row.flags.length) {
    lines.push(`Flags: ${row.flags.join(" · ")}`);
  }
  if (!lines.length) {
    return null;
  }
  return {
    title: row.id,
    lines,
  };
}

/**
 * Flatten `views.tree` recursively into indented directory rows with top `type_mix` slices.
 *
 * @param {Record<string, any> | null} report
 */
export function buildTreeRows(report) {
  const rootPath = normalizeFolderPath(report?.path);
  const rootNode = rec(rec(rec(report?.views)?.tree)?.tree);
  if (!rootNode) {
    return [];
  }
  const rootSize = Math.max(1, pickSize(rootNode));
  /** @type {Array<{
   *   name: string,
   *   path: string,
   *   servedPath: string,
   *   kind: string,
   *   depth: number,
   *   files: number,
   *   dirs: number,
   *   size: number,
   *   share: number,
   *   codeLines: number | null,
   *   physicalLines: number | null,
   *   commentLines: number | null,
   *   visibleWords: number | null,
   *   ignoredFiles: number,
   *   ageSeconds: number | null,
   *   timeAt: string | null,
   *   typeMix: Array<{ fileType: string, family: string, files: number, size: number, share: number }>,
   * }>} */
  const out = [];

  /**
   * @param {Record<string, any>} node
   * @param {number} depth
   */
  function visit(node, depth) {
    const relPath = String(node.path ?? "");
    const nodeSize = pickSize(node);
    const allMetrics = rec(rec(node.metrics)?.all);
    const ignoredObj = rec(node.ignored);
    const rawMix = Array.isArray(rec(node.type_mix)?.types) ? rec(node.type_mix)?.types : [];
    const mixDenom = Math.max(
      1,
      rawMix.reduce(
        (/** @type {number} */ acc, /** @type {any} */ item) =>
          acc + pickSize(rec(rec(item?.metrics)?.all)),
        0,
      ),
    );
    const typeMix = rawMix.slice(0, 6).map((/** @type {any} */ item) => {
      const m = rec(rec(item?.metrics)?.all);
      const sz = pickSize(m);
      return {
        fileType: String(item?.file_type ?? "unknown"),
        family: String(item?.family ?? "unknown"),
        files: num(m?.files),
        size: sz,
        share: sz / mixDenom,
      };
    });

    out.push({
      name: String(node.name ?? (relPath || ".")),
      path: relPath,
      servedPath: joinServedPath(rootPath, relPath),
      kind: String(node.kind ?? "dir"),
      depth,
      files: num(node.files),
      dirs: num(node.dirs),
      size: nodeSize,
      share: nodeSize / rootSize,
      codeLines: optNum(allMetrics?.code_lines),
      physicalLines: optNum(allMetrics?.physical_lines),
      commentLines: optNum(allMetrics?.comment_lines),
      visibleWords: optNum(allMetrics?.visible_words),
      ignoredFiles: num(ignoredObj?.files),
      ageSeconds: optNum(node.age_s),
      timeAt: typeof node.time_at === "string" ? node.time_at : null,
      typeMix,
    });

    const children = Array.isArray(node.children) ? node.children : [];
    for (const child of children) {
      const childRec = rec(child);
      if (childRec) {
        visit(childRec, depth + 1);
      }
    }
  }

  visit(rootNode, 0);
  return out;
}

/**
 * Build extra directory analytics popover lines for a **Directory Tree** row; returns
 * `null` when nothing beyond the visible columns exists.
 *
 * @param {ReturnType<typeof buildTreeRows>[number]} row
 * @returns {RowDetailPopover | null}
 */
export function buildTreeRowDetail(row) {
  /** @type {string[]} */
  const lines = [];
  const metaParts = [`${formatPercent(row.share)} of total size`];
  if (row.dirs > 0) {
    metaParts.push(`${formatCount(row.dirs)} ${row.dirs === 1 ? "subdir" : "subdirs"}`);
  }
  if (row.ignoredFiles > 0) {
    metaParts.push(`${formatCount(row.ignoredFiles)} ignored`);
  }
  if (row.dirs > 0 || row.ignoredFiles > 0 || row.path) {
    lines.push(metaParts.join(" · "));
  }
  if (row.physicalLines !== null && row.physicalLines > 0) {
    const cmt =
      row.commentLines !== null && row.commentLines > 0
        ? ` · ${formatCount(row.commentLines)} comments`
        : "";
    lines.push(`${formatCount(row.physicalLines)} physical lines${cmt}`);
  }
  if (row.visibleWords !== null && row.visibleWords > 0) {
    lines.push(`${formatCount(row.visibleWords)} prose words`);
  }
  if (!lines.length) {
    return null;
  }
  return {
    title: row.path ? `${row.path}/` : ".",
    lines,
    actionHint: row.path ? "Click row to open folder" : null,
  };
}

/**
 * Project the active classification tab (`languages` | `families` | `types` | `extensions`).
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildClassificationRows(report, state) {
  const views = rec(report?.views);
  const tab = state.classificationTab;

  if (tab === "extensions") {
    const extView = rec(views?.extensions);
    const rawExts = Array.isArray(extView?.extensions) ? extView.extensions : [];
    const totalSize = Math.max(
      1,
      rawExts.reduce(
        (/** @type {number} */ acc, /** @type {any} */ item) => acc + pickSize(rec(item)),
        0,
      ),
    );
    const rows = rawExts.map((entry) => {
      const r = rec(entry) ?? {};
      const sz = pickSize(r);
      return {
        id: String(r.extension ?? "(none)"),
        label: String(r.extension ?? "(none)"),
        family: "unknown",
        files: num(r.files),
        size: sz,
        codeLines: /** @type {number | null} */ (null),
        share: sz / totalSize,
        physicalLines: /** @type {number | null} */ (null),
        commentLines: /** @type {number | null} */ (null),
        documentWords: /** @type {number | null} */ (null),
        paragraphs: /** @type {number | null} */ (null),
        flags: /** @type {string[]} */ ([]),
        filterableLanguage: false,
      };
    });
    return sortRows(rows, state.sortBy.classification ?? { key: "size", dir: "desc" });
  }

  const rawCodeLangs = rec(rec(views?.code)?.code)?.languages;
  const codeLangSet = new Set(
    (Array.isArray(rawCodeLangs) ? rawCodeLangs : []).map((/** @type {any} */ entry) =>
      String(rec(entry)?.language ?? ""),
    ),
  );

  const metricsView = rec(rec(views?.[tab])?.metrics);
  const rawRows = Array.isArray(metricsView?.rows) ? metricsView.rows : [];
  const totalSize = Math.max(
    1,
    rawRows.reduce(
      (/** @type {number} */ acc, /** @type {any} */ item) => acc + pickSize(rec(item)),
      0,
    ),
  );
  const rows = rawRows.map((entry) => {
    const r = rec(entry) ?? {};
    const m = rec(r.metrics);
    const sz = pickSize(r);
    const id = String(r.id ?? "unknown");
    return {
      id,
      label: id,
      family: String(r.family ?? id),
      files: num(r.files),
      size: sz,
      codeLines: optNum(m?.code_lines),
      share: ratioFromShare(r.share, sz, totalSize),
      physicalLines: optNum(m?.physical_lines),
      commentLines: optNum(m?.comment_lines),
      documentWords: optNum(m?.document_words),
      paragraphs: optNum(m?.paragraphs),
      flags: formatFlagParts(rec(rec(r.detection)?.flags)),
      filterableLanguage: tab === "languages" && codeLangSet.has(id),
    };
  });
  return sortRows(rows, state.sortBy.classification ?? { key: "size", dir: "desc" });
}

/**
 * Build extra analytics popover lines for a **Classification** row; returns `null` when
 * nothing beyond the visible columns exists (e.g. `Extensions`), keeping static rows calm.
 *
 * @param {ReturnType<typeof buildClassificationRows>[number]} row
 * @param {boolean} isFiltered
 * @returns {RowDetailPopover | null}
 */
export function buildClassificationDetail(row, isFiltered) {
  /** @type {string[]} */
  const lines = [];
  if (row.physicalLines !== null && row.physicalLines > 0) {
    const cmt =
      row.commentLines !== null && row.commentLines > 0
        ? ` · ${formatCount(row.commentLines)} comments`
        : "";
    lines.push(`${formatCount(row.physicalLines)} physical lines${cmt}`);
  }
  if (row.documentWords !== null && row.documentWords > 0) {
    const para =
      row.paragraphs !== null && row.paragraphs > 0
        ? ` · ${formatCount(row.paragraphs)} paragraphs`
        : "";
    lines.push(`${formatCount(row.documentWords)} prose words${para}`);
  }
  if (row.flags.length) {
    lines.push(`Flags: ${row.flags.join(" · ")}`);
  }
  if (!lines.length && !row.filterableLanguage) {
    return null;
  }
  return {
    title: row.family && row.family !== row.label ? `${row.label} (${row.family})` : row.label,
    lines,
    actionHint: row.filterableLanguage
      ? isFiltered
        ? "Click row to clear language filter"
        : "Click row to filter visualizations and files"
      : null,
  };
}

/**
 * Project the active ranked files tab (`largest` | `recent`), applying any cross-filters.
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildRankedFileRows(report, state) {
  const rootPath = normalizeFolderPath(report?.path);
  const viewObj = rec(rec(report?.views)?.[state.filesTab]);
  const rawFiles = Array.isArray(viewObj?.files) ? viewObj.files : [];

  const rows = rawFiles
    .map((entry) => {
      const r = rec(entry) ?? {};
      const cls = rec(r.classification);
      const allMetrics = rec(rec(r.metrics)?.all);
      const relPath = String(r.path ?? "");
      const fileType = String(cls?.file_type ?? "unknown");
      const family = String(cls?.family ?? "unknown");
      return {
        path: relPath,
        servedPath: joinServedPath(rootPath, relPath),
        fileType,
        family,
        size: pickSize(r),
        codeLines: optNum(allMetrics?.code_lines),
        physicalLines: optNum(allMetrics?.physical_lines),
        commentLines: optNum(allMetrics?.comment_lines),
        visibleWords: optNum(allMetrics?.visible_words),
        flags: formatFlagParts(rec(cls?.flags)),
        ageSeconds: optNum(r.age_s),
        timeAt: typeof r.time_at === "string" ? r.time_at : null,
        ignored: Boolean(r.ignored),
      };
    })
    .filter((row) => {
      if (state.filterLanguage && row.fileType !== state.filterLanguage) {
        return false;
      }
      if (state.filterDir !== null) {
        if (state.filterDir === "") {
          if (row.path.includes("/")) {
            return false;
          }
        } else if (row.path !== state.filterDir && !row.path.startsWith(`${state.filterDir}/`)) {
          return false;
        }
      }
      return true;
    });

  const defaultSort =
    state.filesTab === "recent"
      ? { key: "ageSeconds", dir: /** @type {"asc"} */ ("asc") }
      : { key: "size", dir: /** @type {"desc"} */ ("desc") };
  return {
    rows: sortRows(rows, state.sortBy.files ?? defaultSort),
    bound: rec(viewObj?.bound),
  };
}

/**
 * Build extra file analytics popover lines for a **Largest & Recent Files** row, joining
 * `fdu` metrics and `graph.files` coupling/symbol metrics when present.
 *
 * @param {ReturnType<typeof buildRankedFileRows>["rows"][number]} row
 * @param {Record<string, any> | null} graph
 * @returns {RowDetailPopover | null}
 */
export function buildFileRowDetail(row, graph) {
  /** @type {string[]} */
  const lines = [];
  if (row.physicalLines !== null && row.physicalLines > 0) {
    const cmt =
      row.commentLines !== null && row.commentLines > 0
        ? ` · ${formatCount(row.commentLines)} comments`
        : "";
    lines.push(`${formatCount(row.physicalLines)} physical lines${cmt}`);
  }
  if (row.visibleWords !== null && row.visibleWords > 0) {
    lines.push(`${formatCount(row.visibleWords)} prose words`);
  }
  if (row.flags.length) {
    lines.push(`Flags: ${row.flags.join(" · ")}`);
  }

  const graphFiles = Array.isArray(graph?.files) ? graph.files : [];
  const gf = rec(graphFiles.find((item) => rec(item)?.path === row.path));
  if (gf) {
    const inDeg = num(gf.in_degree);
    const outDeg = num(gf.out_degree);
    const syms = num(gf.symbol_count);
    const blast = num(gf.blast_radius);
    const cycle = typeof gf.scc_id === "number" ? ` · cycle #${gf.scc_id + 1}` : "";
    lines.push(
      `Graph: ${formatCount(syms)} ${syms === 1 ? "symbol" : "symbols"} · ${inDeg} in · ${outDeg} out · blast ${formatCount(blast)}${cycle}`,
    );
  }
  if (!lines.length) {
    return null;
  }
  return {
    title: row.path,
    lines,
    actionHint: "Click row to open file",
  };
}

/**
 * Project `views.ages` bands with direct and cumulative share ratios.
 *
 * @param {Record<string, any> | null} report
 */
export function buildAgeBandRows(report) {
  const agesView = rec(rec(report?.views)?.ages);
  const bands = Array.isArray(agesView?.bands) ? agesView.bands : [];
  const totalObj = rec(agesView?.total);
  const totalSize = Math.max(1, pickSize(totalObj));
  const totalFiles = Math.max(1, num(totalObj?.files));

  return bands.map((entry) => {
    const r = rec(entry) ?? {};
    const cum = rec(r.cumulative);
    const sz = pickSize(r);
    const cumSize = pickSize(cum);
    return {
      band: String(r.band ?? "unknown"),
      files: num(r.files),
      size: sz,
      share: sz / totalSize,
      fileShare: num(r.files) / totalFiles,
      cumulativeFiles: num(cum?.files),
      cumulativeSize: cumSize,
      cumulativeShare: cumSize / totalSize,
    };
  });
}

/**
 * Project provenance, ignore rules, and coverage diagnostics for the disclosure panel.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 */
export function buildDiagnosticsModel(report, graph) {
  const status = rec(report?.status);
  const provenance = rec(report?.provenance);
  const ignoreRules = rec(report?.ignore_rules);
  const analysis = rec(report?.analysis);
  const graphCov = rec(graph?.coverage);

  const complete = Boolean(status?.complete ?? true);
  const errors = Array.isArray(status?.errors) ? status.errors : [];
  const errorsOmitted = num(status?.errors_omitted);
  const analyzers = Array.isArray(analysis?.analyzers)
    ? analysis.analyzers
        .map((/** @type {any} */ a) => (a?.id ? `${a.id}@v${a.version ?? "?"}` : null))
        .filter(Boolean)
    : [];
  const graphNotes = Array.isArray(graphCov?.notes) ? graphCov.notes.map(String) : [];

  return {
    generator: typeof report?.generator === "string" ? report.generator : "fdu",
    complete,
    errorsCount: errors.length + errorsOmitted,
    source: typeof provenance?.source === "string" ? provenance.source : "unknown",
    freshness: typeof provenance?.freshness === "string" ? provenance.freshness : "unknown",
    ignoreFilesApplied: num(ignoreRules?.applied),
    ignoreRulesCount: num(ignoreRules?.rules),
    ignoreRulesRefused: num(ignoreRules?.refused),
    analyzers,
    graphStrategy: typeof graph?.strategy === "string" ? graph.strategy : null,
    graphComplete: typeof graph?.complete === "boolean" ? graph.complete : null,
    graphAdmitted: optNum(graphCov?.admitted_files),
    graphCapped: optNum(graphCov?.capped_files),
    graphUnread: optNum(graphCov?.unread_files),
    graphNotes,
  };
}
