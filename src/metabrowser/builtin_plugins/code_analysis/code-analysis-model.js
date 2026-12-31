// Pure, browserless state and data-projection model for the Code Analysis folder tab.
//
// Owns default control choices (`ignored: "exclude"`), query-parameter assembly for
// `/api/plugin/code-analysis/report` and `/graph`, sorting and cross-filtering, KPI
// ribbon derivation, and row projections for all 11 `fdu.report/14` views. Runs in Node
// without a DOM via `tests/dom/code-analysis-view-session.js`.

/** @typedef {"exclude" | "include" | "only"} IgnoredMode */
/** @typedef {"allocated" | "apparent"} SizeMode */
/** @typedef {"changed" | "modified"} TimeMode */
/** @typedef {"languages" | "families" | "types" | "extensions"} ClassificationTab */
/** @typedef {"largest" | "recent"} FilesTab */
/** @typedef {"terrain" | "bowtie" | "karyotype"} VizMode */
/** @typedef {{ key: string, dir: "asc" | "desc" }} TableSort */

/**
 * @typedef {{
 *   ignored: IgnoredMode,
 *   size: SizeMode,
 *   time: TimeMode,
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
  size: "allocated",
  time: "changed",
  classificationTab: "languages",
  filesTab: "largest",
  vizMode: "terrain",
  filterLanguage: null,
  filterDir: null,
  diagnosticsOpen: false,
  sortBy: Object.freeze({}),
});

/** @type {ReadonlyArray<{ value: IgnoredMode, label: string }>} */
export const IGNORED_OPTIONS = Object.freeze([
  Object.freeze({ value: "exclude", label: "Exclude ignored" }),
  Object.freeze({ value: "include", label: "Include ignored" }),
  Object.freeze({ value: "only", label: "Ignored only" }),
]);

/** @type {ReadonlyArray<{ value: SizeMode, label: string }>} */
export const SIZE_OPTIONS = Object.freeze([
  Object.freeze({ value: "allocated", label: "Allocated" }),
  Object.freeze({ value: "apparent", label: "Apparent" }),
]);

/** @type {ReadonlyArray<{ value: TimeMode, label: string }>} */
export const TIME_OPTIONS = Object.freeze([
  Object.freeze({ value: "changed", label: "Changed" }),
  Object.freeze({ value: "modified", label: "Modified" }),
]);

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
    size: DEFAULT_STATE.size,
    time: DEFAULT_STATE.time,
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
    size: state.size,
    time: state.time,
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
 * The files a visualization can open. Reports without a full file list still
 * carry the largest files. A closed keyboard browser needs only the first row.
 *
 * @param {Record<string, any> | null} projection
 * @returns {Generator<Record<string, any>>}
 */
export function* sourceFiles(projection) {
  const rows = Array.isArray(projection?.files)
    ? projection.files
    : projection?.views?.largest?.files;
  for (const row of Array.isArray(rows) ? rows : []) {
    if (typeof row?.path === "string" && row.path) {
      yield row;
    }
  }
}

/**
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 */
export function hasSourceFiles(report, graph) {
  return !sourceFiles(graph).next().done || !sourceFiles(report).next().done;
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
 * Compute byte count according to the active size basis (`allocated` | `apparent`).
 *
 * @param {Record<string, any> | null} row
 * @param {SizeMode} sizeMode
 * @returns {number}
 */
export function pickSize(row, sizeMode) {
  if (!row) {
    return 0;
  }
  if (sizeMode === "apparent") {
    return num(row.bytes);
  }
  return num(row.allocated ?? row.allocated_bytes ?? row.bytes);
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
  const sizeBytes = pickSize(summary ?? rec(report?.selected), state.size);
  const ignoredSummary = rec(summary?.ignored);
  const ignoredFiles = num(ignoredSummary?.files);
  const ignoredLabel =
    state.ignored === "exclude"
      ? "gitignored excluded"
      : state.ignored === "only"
        ? "gitignored only"
        : `${formatCount(ignoredFiles)} gitignored`;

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
      detail: `${formatCount(commentLines)} comments · ${formatCount(blankLines)} blank · ${formatCount(analyzedLangs)} languages`,
      tone: "neutral",
    },
    {
      id: "files",
      label: "Files & size",
      value: `${formatCount(filesCount)} files`,
      detail: `${formatBytes(sizeBytes)} (${state.size}) · ${formatCount(dirsCount)} dirs · ${ignoredLabel}`,
      tone: "neutral",
    },
    {
      id: "docs",
      label: "Prose & docs",
      value: docWords > 0 ? `${formatCount(docWords)} words` : "0 words",
      detail:
        docFiles > 0 && docPages !== null
          ? `${docPages.toFixed(1)} pages · ${formatCount(docFiles)} doc files`
          : "No prose documents in selection",
      tone: "neutral",
    },
    {
      id: "graph",
      label: "Code structure",
      value: symbols !== null ? `${formatCount(symbols)} symbols` : "—",
      detail:
        edges !== null && cycles !== null
          ? `${formatCount(edges)} internal deps · ${formatCount(cycles)} cycle${cycles === 1 ? "" : "s"}`
          : "Graph not loaded",
      tone: cycles !== null && cycles > 0 ? "warning" : "neutral",
    },
  ];
}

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
      codeLines,
      commentLines,
      blankLines,
      commentRatio: totalLines > 0 ? commentLines / totalLines : 0,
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
      size: pickSize(r, state.size),
      words,
      paragraphs: num(m.paragraphs),
      pages: optNum(p.pages) ?? 0,
      share: ratioFromShare(r.share, words, totalWords),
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
 * Flatten `views.tree` recursively into indented directory rows with top `type_mix` slices.
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildTreeRows(report, state) {
  const rootPath = normalizeFolderPath(report?.path);
  const rootNode = rec(rec(rec(report?.views)?.tree)?.tree);
  if (!rootNode) {
    return [];
  }
  const rootSize = Math.max(1, pickSize(rootNode, state.size));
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
   *   ageSeconds: number | null,
   *   typeMix: Array<{ fileType: string, family: string, files: number, size: number, share: number }>,
   * }>} */
  const out = [];

  /**
   * @param {Record<string, any>} node
   * @param {number} depth
   */
  function visit(node, depth) {
    const relPath = String(node.path ?? "");
    const nodeSize = pickSize(node, state.size);
    const allMetrics = rec(rec(node.metrics)?.all);
    const rawMix = Array.isArray(rec(node.type_mix)?.types) ? rec(node.type_mix)?.types : [];
    const mixDenom = Math.max(
      1,
      rawMix.reduce(
        (/** @type {number} */ acc, /** @type {any} */ item) =>
          acc + pickSize(rec(rec(item?.metrics)?.all), state.size),
        0,
      ),
    );
    const typeMix = rawMix.slice(0, 6).map((/** @type {any} */ item) => {
      const m = rec(rec(item?.metrics)?.all);
      const sz = pickSize(m, state.size);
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
      ageSeconds: optNum(node.age_s),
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
        (/** @type {number} */ acc, /** @type {any} */ item) =>
          acc + pickSize(rec(item), state.size),
        0,
      ),
    );
    const rows = rawExts.map((entry) => {
      const r = rec(entry) ?? {};
      const sz = pickSize(r, state.size);
      return {
        id: String(r.extension ?? "(none)"),
        label: String(r.extension ?? "(none)"),
        family: "unknown",
        files: num(r.files),
        size: sz,
        codeLines: /** @type {number | null} */ (null),
        share: sz / totalSize,
      };
    });
    return sortRows(rows, state.sortBy.classification ?? { key: "size", dir: "desc" });
  }

  const metricsView = rec(rec(views?.[tab])?.metrics);
  const rawRows = Array.isArray(metricsView?.rows) ? metricsView.rows : [];
  const totalSize = Math.max(
    1,
    rawRows.reduce(
      (/** @type {number} */ acc, /** @type {any} */ item) => acc + pickSize(rec(item), state.size),
      0,
    ),
  );
  const rows = rawRows.map((entry) => {
    const r = rec(entry) ?? {};
    const m = rec(r.metrics);
    const sz = pickSize(r, state.size);
    const id = String(r.id ?? "unknown");
    return {
      id,
      label: id,
      family: String(r.family ?? id),
      files: num(r.files),
      size: sz,
      codeLines: optNum(m?.code_lines),
      share: ratioFromShare(r.share, sz, totalSize),
    };
  });
  return sortRows(rows, state.sortBy.classification ?? { key: "size", dir: "desc" });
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
        size: pickSize(r, state.size),
        codeLines: optNum(allMetrics?.code_lines),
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
 * Project `views.ages` bands with direct and cumulative share ratios.
 *
 * @param {Record<string, any> | null} report
 * @param {CodeAnalysisState} state
 */
export function buildAgeBandRows(report, state) {
  const agesView = rec(rec(report?.views)?.ages);
  const bands = Array.isArray(agesView?.bands) ? agesView.bands : [];
  const totalObj = rec(agesView?.total);
  const totalSize = Math.max(1, pickSize(totalObj, state.size));
  const totalFiles = Math.max(1, num(totalObj?.files));

  return bands.map((entry) => {
    const r = rec(entry) ?? {};
    const cum = rec(r.cumulative);
    const sz = pickSize(r, state.size);
    const cumSize = pickSize(cum, state.size);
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
