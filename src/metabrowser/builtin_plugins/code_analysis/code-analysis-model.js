// Browserless projections for the Code Analysis folder tab.
// Line counts always come from measured code analysis; physical lines and file sizes
// are never silently substituted for measured code lines.

/** @typedef {"exclude" | "include"} IgnoredMode */
/** @typedef {"tangle" | "largest" | "blast" | "deps"} HotspotTab */
/**
 * @typedef {{
 *   ignored: IgnoredMode,
 *   diagnosticsOpen: boolean,
 *   activeLanguage: string | null,
 *   hotspotTab: HotspotTab,
 *   cycleInspectorOpen: boolean,
 *   cycleSccIndex: number,
 *   cycleFocusPath: string | null,
 *   cycleShowAllEdges: boolean,
 * }} CodeAnalysisState
 */

/** @type {Readonly<CodeAnalysisState>} */
export const DEFAULT_STATE = Object.freeze({
  ignored: "exclude",
  diagnosticsOpen: false,
  activeLanguage: null,
  hotspotTab: "tangle",
  cycleInspectorOpen: false,
  cycleSccIndex: 0,
  cycleFocusPath: null,
  cycleShowAllEdges: false,
});

/** Match the Files and Overview size and time bases. */
export const UI_SIZE_MODE = "apparent";
export const UI_TIME_MODE = "modified";

/** Presentation bound for the short folder list, rather than a claim about omitted paths. */
const FOLDER_ROW_LIMIT = 5;
/** Presentation bound for hotspot tables. */
const HOTSPOT_ROW_LIMIT = 12;
/** Convert a fraction to the percentage the table displays. */
const PERCENT_SCALE = 100;
/** @typedef {MetabrowserPublicSdk["formatInteger"]} FormatInteger */

/** Canonical family -> fdu graph dialect query list (preserves TSX under TypeScript, JSX under JavaScript, C & C++ under c-cpp). */
const GRAPH_FAMILY_DIALECTS = Object.freeze(
  /** @type {Readonly<Record<string, string>>} */ ({
    python: "python",
    javascript: "javascript,jsx",
    typescript: "typescript,tsx",
    rust: "rust",
    lean: "lean",
    "c-cpp": "c,cpp",
  }),
);

/** Dialects supported by fdu 0.8.1 when capability metadata is absent. */
const DEFAULT_SUPPORTED_GRAPH_LANGUAGES = Object.freeze([
  "python",
  "javascript",
  "jsx",
  "typescript",
  "tsx",
  "rust",
  "lean",
]);

/** @returns {CodeAnalysisState} */
export function createInitialState() {
  return { ...DEFAULT_STATE };
}

/** @param {CodeAnalysisState} state @param {Partial<CodeAnalysisState>} patch */
export function withControl(state, patch) {
  return { ...state, ...patch };
}

/** @param {string | null | undefined} path */
export function normalizeFolderPath(path) {
  const trimmed = String(path ?? "").replace(/^\/+|\/+$/g, "");
  return trimmed === "." ? "" : trimmed;
}

/**
 * Join a served folder base path with a relative path safely.
 * @param {string | null | undefined} basePath
 * @param {string | null | undefined} relPath
 */
export function joinServedPath(basePath, relPath) {
  const base = normalizeFolderPath(basePath);
  const rel = normalizeFolderPath(relPath);
  if (!base) {
    return rel;
  }
  if (!rel) {
    return base;
  }
  return `${base}/${rel}`;
}

/**
 * Request the normalized report projection without per-file rows so first paint stays fast.
 * @param {string | null | undefined} path
 * @param {CodeAnalysisState} state
 * @param {{ fresh?: boolean }} [options]
 * @returns {Record<string, string>}
 */
export function reportParams(path, state, options = {}) {
  const params = {
    path: normalizeFolderPath(path),
    ignored: state.ignored,
    size: UI_SIZE_MODE,
    time: UI_TIME_MODE,
    depth: "1",
    type_mix: "0",
    views: "summary,tree,code",
    include_files: "0",
  };
  return options.fresh ? { ...params, fresh: "1" } : params;
}

/**
 * Request the structural import graph projection.
 * @param {string | null | undefined} path
 * @param {CodeAnalysisState} state
 * @param {{ fresh?: boolean, lang?: string | null }} [options]
 * @returns {Record<string, string>}
 */
export function graphParams(path, state, options = {}) {
  /** @type {Record<string, string>} */
  const params = {
    path: normalizeFolderPath(path),
    ignored: state.ignored,
    max_symbols_per_file: "0",
  };
  if (options.lang) {
    params.lang = options.lang;
  }
  if (options.fresh) {
    params.fresh = "1";
  }
  return params;
}

/**
 * Request bounded Git history, Code River series, PR lineage, and per-file churn.
 * @param {string | null | undefined} path
 * @param {{ fresh?: boolean }} [options]
 * @returns {Record<string, string>}
 */
export function historyParams(path, options = {}) {
  /** @type {Record<string, string>} */
  const params = {
    path: normalizeFolderPath(path),
  };
  if (options.fresh) {
    params.fresh = "1";
  }
  return params;
}

/**
 * Extract the active fdu binary's supported graph dialects from `/graph` or `/report`.
 * Falls back to fdu 0.8.1's 7 dialects when neither payload advertises capabilities.
 *
 * @param {Record<string, unknown> | null | undefined} report
 * @param {Record<string, unknown> | null | undefined} [graph]
 * @returns {ReadonlyArray<string>}
 */
export function supportedGraphLanguages(report, graph = null) {
  const fromGraph = Array.isArray(graph?.supported_languages) ? graph.supported_languages : null;
  if (fromGraph) {
    return fromGraph.filter((item) => typeof item === "string").map((s) => s.toLowerCase());
  }
  const fdu = record(report?.fdu);
  const caps = record(fdu?.capabilities);
  const fromReport = Array.isArray(fdu?.supported_graph_languages)
    ? fdu.supported_graph_languages
    : Array.isArray(caps?.graph_languages)
      ? caps.graph_languages
      : null;
  if (fromReport) {
    return fromReport.filter((item) => typeof item === "string").map((s) => s.toLowerCase());
  }
  return DEFAULT_SUPPORTED_GRAPH_LANGUAGES;
}

/**
 * Return the `lang` query string for a canonical language family when supported by the
 * active fdu binary's graph dialects.
 *
 * @param {string | null | undefined} familyId
 * @param {ReadonlyArray<string> | null | undefined} [supportedLanguages]
 * @returns {string | null}
 */
export function graphDialectsForFamily(familyId, supportedLanguages) {
  if (!familyId) {
    return null;
  }
  const raw = GRAPH_FAMILY_DIALECTS[familyId.toLowerCase()];
  if (!raw) {
    return null;
  }
  if (!supportedLanguages) {
    return raw;
  }
  const supported = new Set(supportedLanguages.map((lang) => lang.trim().toLowerCase()));
  const matching = raw.split(",").filter((dialect) => supported.has(dialect));
  return matching.length > 0 ? matching.join(",") : null;
}

/** @param {unknown} value @returns {Record<string, unknown> | null} */
function record(value) {
  return value && typeof value === "object" && !Array.isArray(value)
    ? /** @type {Record<string, unknown>} */ (value)
    : null;
}

/** @param {unknown} value @returns {number | null} */
function count(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null;
}

/** @param {number | null | undefined} ratio */
export function formatPercent(ratio) {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) {
    return "—";
  }
  return `${(ratio * PERCENT_SCALE).toFixed(1)}%`;
}

/** @param {Record<string, unknown> | null} report */
function codeView(report) {
  return record(record(record(report?.views)?.code)?.code);
}

/**
 * Preserve unknown and unsupported counts while retaining a measured zero.
 * An empty source population has an exact zero total, but an unsupported population
 * has no measured line count even when FDU supplies zero-valued accumulators.
 * @param {Record<string, unknown> | null} selected
 */
function codeCounts(selected) {
  const sourceFiles = count(selected?.source_files);
  const analyzedFiles = count(selected?.analyzed_files);
  const measured =
    analyzedFiles !== null && (analyzedFiles > 0 || (sourceFiles === 0 && analyzedFiles === 0));
  return {
    sourceFiles,
    analyzedFiles,
    missingRecords: count(selected?.missing_records),
    unsupportedFiles: count(record(selected?.coverage)?.unsupported),
    codeLines: measured ? count(selected?.code_lines) : null,
    commentLines: measured ? count(selected?.comment_lines) : null,
    blankLines: measured ? count(selected?.blank_lines) : null,
  };
}

/** @param {ReturnType<typeof codeCounts>} counts @param {FormatInteger} formatInteger */
function coverageText(counts, formatInteger) {
  if (counts.sourceFiles === null || counts.analyzedFiles === null) {
    return "Source-file coverage unavailable";
  }
  const parts = [
    `${formatInteger(counts.analyzedFiles)} of ${formatInteger(counts.sourceFiles)} source ${counts.sourceFiles === 1 ? "file" : "files"} measured`,
  ];
  if (counts.unsupportedFiles !== null && counts.unsupportedFiles > 0) {
    parts.push(`${formatInteger(counts.unsupportedFiles)} unsupported`);
  }
  if (counts.missingRecords !== null && counts.missingRecords > 0) {
    parts.push(
      `${formatInteger(counts.missingRecords)} missing ${counts.missingRecords === 1 ? "record" : "records"}`,
    );
  }
  return parts.join(" · ");
}

/**
 * Read the selected report totals directly, with visible notes for incomplete reports.
 * @param {Record<string, unknown> | null} report
 * @param {FormatInteger} formatInteger
 */
export function buildSummaryModel(report, formatInteger) {
  const counts = codeCounts(record(codeView(report)?.selected));
  const status = record(report?.status);
  const complete = typeof status?.complete === "boolean" ? status.complete : null;
  const errors = Array.isArray(status?.errors) ? status.errors.length : 0;
  const errorsCount = errors + (count(status?.errors_omitted) ?? 0);
  const notes = [];
  if (complete === false) {
    notes.push("Partial report: totals cover only the files FDU could inspect.");
  } else if (complete === null) {
    notes.push("Report completeness is unknown.");
  }
  if (errorsCount > 0) {
    notes.push(
      `${formatInteger(errorsCount)} scan ${errorsCount === 1 ? "error" : "errors"} may have left out some paths.`,
    );
  }
  return { ...counts, complete, coverageText: coverageText(counts, formatInteger), notes };
}

/** FDU identifiers that differ from the shared file-family registry. */
const FAMILY_ALIASES = Object.freeze(
  /** @type {Readonly<Record<string, string>>} */ ({
    c: "c-cpp",
    cpp: "c-cpp",
    "c++": "c-cpp",
    cxx: "c-cpp",
    cc: "c-cpp",
    objc: "c-cpp",
    "objective-c": "c-cpp",
    "c#": "csharp",
    text: "plain-text",
    txt: "plain-text",
    jsx: "javascript",
    tsx: "typescript",
    bash: "shell",
    zsh: "shell",
    sh: "shell",
    fish: "shell",
    yml: "yaml",
    lean4: "lean",
  }),
);

/**
 * Normalize an FDU language identifier into its canonical Metabrowser family ID.
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @param {unknown} rawKey
 */
export function canonicalLanguageFamily(mb, rawKey) {
  const distKey = resolveDistributionKey(mb, rawKey);
  if (distKey.startsWith("family:")) {
    return distKey.slice("family:".length);
  }
  const key = String(rawKey ?? "")
    .trim()
    .toLowerCase();
  return FAMILY_ALIASES[key] ?? key;
}

/**
 * Use Overview's family identity rather than assigning a local palette.
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @param {unknown} rawKey
 */
export function resolveDistributionKey(mb, rawKey) {
  const key = String(rawKey ?? "")
    .trim()
    .toLowerCase();
  if (!key || key === "unknown" || key === "other") {
    return "";
  }
  if (key.startsWith("family:")) {
    return key;
  }
  if (key.startsWith(".")) {
    return mb?.fileTypes?.distributionKeyForExtension(key) ?? "";
  }
  const family = FAMILY_ALIASES[key] ?? key;
  const entry = mb?.fileTypes?.families.find(
    (item) => item.id === family || item.label.toLowerCase() === key,
  );
  return entry ? `family:${entry.id}` : "";
}

/**
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @param {unknown} rawKey
 */
export function resolveDistributionColorEntry(mb, rawKey) {
  const key = resolveDistributionKey(mb, rawKey);
  const entry = key ? mb?.fileTypes?.distributionColor(key) : null;
  return entry ? { key, light: entry.light, dark: entry.dark } : null;
}

/**
 * One language table ordered by measured source lines with unmeasured rows last.
 * @param {Record<string, unknown> | null} report
 * @param {FormatInteger} formatInteger
 */
export function buildCodeLanguageRows(report, formatInteger) {
  const code = codeView(report);
  const total = buildSummaryModel(report, formatInteger);
  const languages = Array.isArray(code?.languages) ? code.languages : [];
  const rows = languages.map((value) => {
    const language = record(value);
    const counts = codeCounts(record(language?.selected));
    const share =
      counts.codeLines !== null && total.codeLines !== null && total.codeLines > 0
        ? counts.codeLines / total.codeLines
        : counts.codeLines === 0 && total.codeLines === 0
          ? 0
          : null;
    const commentRatio =
      counts.codeLines !== null &&
      counts.commentLines !== null &&
      counts.codeLines + counts.commentLines > 0
        ? counts.commentLines / (counts.codeLines + counts.commentLines)
        : null;
    return {
      language: typeof language?.language === "string" ? language.language : "unknown",
      ...counts,
      share,
      commentRatio,
      coverageText:
        counts.codeLines === null
          ? "Unmeasured"
          : counts.sourceFiles === counts.analyzedFiles
            ? null
            : coverageText(counts, formatInteger),
    };
  });
  rows.sort((a, b) => {
    if (a.codeLines === null || b.codeLines === null) {
      return a.codeLines === b.codeLines ? 0 : a.codeLines === null ? 1 : -1;
    }
    return b.codeLines - a.codeLines || a.language.localeCompare(b.language);
  });
  const displayedCodeLines = rows.reduce((sum, row) => sum + (row.codeLines ?? 0), 0);
  const omittedCodeLines = total.codeLines === null ? null : total.codeLines - displayedCodeLines;
  const bound = record(code?.bound);
  const limited =
    (omittedCodeLines !== null && omittedCodeLines > 0) ||
    (count(code?.share_omitted) ?? 0) > 0 ||
    (count(bound?.omitted) ?? 0) > 0;
  const note = limited
    ? omittedCodeLines !== null && omittedCodeLines > 0
      ? `Partial language table: ${formatInteger(omittedCodeLines)} measured code lines are not shown.`
      : "Partial language table: FDU omitted some language rows."
    : null;
  return { rows, total, note };
}

/**
 * Rank only immediate directories present in the tree. The exact remainder includes
 * root files, smaller directories, and paths omitted from FDU's tree projection.
 * @param {Record<string, unknown> | null} report
 */
export function buildFolderRows(report) {
  const totalCodeLines = codeCounts(record(codeView(report)?.selected)).codeLines;
  const tree = record(record(record(report?.views)?.tree)?.tree);
  const children = Array.isArray(tree?.children) ? tree.children : [];
  const rows = children.flatMap((value) => {
    const node = record(value);
    const path = typeof node?.path === "string" ? node.path : "";
    const metrics = record(record(node?.metrics)?.all);
    const measured = count(record(record(metrics?.coverage)?.code)?.measured_files);
    const codeLines = count(metrics?.code_lines);
    if (node?.kind !== "dir" || !path || measured === 0 || codeLines === null || codeLines <= 0) {
      return [];
    }
    return [{ name: `${path.replace(/\/$/, "")}/`, path, codeLines, share: 0, isOther: false }];
  });
  rows.sort((a, b) => b.codeLines - a.codeLines || a.path.localeCompare(b.path));
  const displayed = rows.slice(0, FOLDER_ROW_LIMIT);
  const displayedCode = displayed.reduce((sum, row) => sum + row.codeLines, 0);
  if (totalCodeLines === null || displayedCode > totalCodeLines) {
    return { rows: [], totalCodeLines };
  }
  for (const row of displayed) {
    row.share = totalCodeLines > 0 ? row.codeLines / totalCodeLines : 0;
  }
  const remainder = totalCodeLines - displayedCode;
  if (remainder > 0) {
    displayed.push({
      name: "Other paths",
      path: "",
      codeLines: remainder,
      share: remainder / totalCodeLines,
      isOther: true,
    });
  }
  return { rows: displayed, totalCodeLines };
}

/**
 * Build honest Structural Hotspots projections from the graph response.
 * Preserves measured SLOC (`codeLines: number | null`) and discloses when displayed
 * graph files are a bounded top-N subset of a larger repository.
 *
 * @param {Record<string, unknown> | null} graph
 * @param {string | null} activeLanguageFamily
 * @param {FormatInteger} formatInteger
 */
export function buildHotspotsModel(graph, activeLanguageFamily, formatInteger) {
  const totals = record(graph?.totals);
  const rawFiles = Array.isArray(graph?.files) ? graph.files : [];
  const rawDeps = Array.isArray(graph?.external_deps) ? graph.external_deps : [];
  const totalFiles = count(totals?.files) ?? rawFiles.length;
  const shownFiles = count(totals?.shown_files) ?? rawFiles.length;
  const filesTruncated = Boolean(totals?.files_truncated);
  const cycleCount = count(totals?.cycles) ?? 0;
  const cycleFiles = count(totals?.cycle_files) ?? 0;

  const files = rawFiles.flatMap((item) => {
    const f = record(item);
    if (!f || typeof f.path !== "string") {
      return [];
    }
    const language = typeof f.language === "string" ? f.language : "unknown";
    const family = typeof f.family === "string" ? f.family : (FAMILY_ALIASES[language] ?? language);
    if (activeLanguageFamily && family !== activeLanguageFamily) {
      return [];
    }
    const inDeg = count(f.in_degree) ?? 0;
    const outDeg = count(f.out_degree) ?? 0;
    return [
      {
        path: f.path,
        servedPath: typeof f.served_path === "string" ? f.served_path : f.path,
        language,
        family,
        role: typeof f.role === "string" ? f.role : "authored-source",
        codeLines: count(f.code_lines),
        physicalLines: count(f.physical_lines),
        symbolCount: count(f.symbol_count) ?? 0,
        inDegree: inDeg,
        outDegree: outDeg,
        tangleIndex: count(f.tangle_index) ?? inDeg * outDeg,
        blastRadius: count(f.blast_radius) ?? 0,
        downstreamReach: count(f.downstream_reach) ?? 0,
        layer: count(f.layer) ?? 0,
        sccId: typeof f.scc_id === "number" ? f.scc_id : null,
        barcode: Array.isArray(f.barcode)
          ? f.barcode.map((v) => (typeof v === "number" ? v : 0))
          : [],
      },
    ];
  });

  const tangleRows = [...files]
    .filter((f) => f.inDegree + f.outDegree > 0)
    .sort(
      (a, b) =>
        b.tangleIndex - a.tangleIndex ||
        b.inDegree + b.outDegree - (a.inDegree + a.outDegree) ||
        (b.codeLines ?? -1) - (a.codeLines ?? -1) ||
        a.path.localeCompare(b.path),
    )
    .slice(0, HOTSPOT_ROW_LIMIT);

  const largestRows = [...files]
    .filter((f) => f.codeLines !== null && f.codeLines > 0)
    .sort(
      (a, b) =>
        (b.codeLines ?? 0) - (a.codeLines ?? 0) ||
        b.symbolCount - a.symbolCount ||
        a.path.localeCompare(b.path),
    )
    .slice(0, HOTSPOT_ROW_LIMIT);

  const blastRows = [...files]
    .filter((f) => f.blastRadius > 0)
    .sort(
      (a, b) =>
        b.blastRadius - a.blastRadius ||
        b.inDegree - a.inDegree ||
        (b.codeLines ?? -1) - (a.codeLines ?? -1) ||
        a.path.localeCompare(b.path),
    )
    .slice(0, HOTSPOT_ROW_LIMIT);

  const depRows = rawDeps
    .flatMap((item) => {
      const d = record(item);
      if (!d || typeof d.package !== "string") {
        return [];
      }
      const language = typeof d.language === "string" ? d.language : "unknown";
      const family = FAMILY_ALIASES[language] ?? language;
      if (activeLanguageFamily && family !== activeLanguageFamily) {
        return [];
      }
      return [
        {
          pkg: d.package,
          language,
          family,
          references: count(d.references) ?? 0,
        },
      ];
    })
    .slice(0, HOTSPOT_ROW_LIMIT);

  const supported = supportedGraphLanguages(null, graph);
  /** @type {string | null} */
  let scopeNote = null;
  if (filesTruncated) {
    scopeNote = `Ranked from top ${formatInteger(shownFiles)} of ${formatInteger(totalFiles)} graph files by coupling and measured code lines.`;
  } else if (activeLanguageFamily && !graphDialectsForFamily(activeLanguageFamily, supported)) {
    scopeNote = supported.some((lang) => lang === "c" || lang === "cpp")
      ? "Structural import graph supports Python, JavaScript/JSX, TypeScript/TSX, Rust, Lean 4, and C/C++."
      : "Structural import graph supports Python, JavaScript/JSX, TypeScript/TSX, Rust, and Lean 4.";
  }

  return {
    totalFiles,
    shownFiles,
    filesTruncated,
    cycleCount,
    cycleFiles,
    tangleRows,
    largestRows,
    blastRows,
    depRows,
    scopeNote,
  };
}

/**
 * Summarize report, graph, and Git history provenance for the collapsed Diagnostics panel.
 * @param {Record<string, unknown> | null} report
 * @param {Record<string, unknown> | null} [graph]
 * @param {Record<string, unknown> | null} [history]
 */
export function buildDiagnosticsModel(report, graph = null, history = null) {
  const provenance = record(report?.provenance);
  const ignore = record(report?.ignore_rules);
  const analysis = record(report?.analysis);
  const analyzers = Array.isArray(analysis?.analyzers) ? analysis.analyzers : [];
  const graphTotals = record(graph?.totals);
  const graphStrategy = typeof graph?.strategy === "string" ? graph.strategy : null;
  const gitAvailable = typeof history?.git_available === "boolean" ? history.git_available : null;
  const gitCommits = count(history?.total_commits);
  const gitBucketUnit = typeof history?.bucket_unit === "string" ? history.bucket_unit : null;
  return {
    generator: typeof report?.generator === "string" ? report.generator : "Unknown",
    source: typeof provenance?.source === "string" ? provenance.source : "unknown",
    freshness: typeof provenance?.freshness === "string" ? provenance.freshness : "unknown",
    ignoreFilesApplied: count(ignore?.applied),
    ignoreRulesCount: count(ignore?.rules),
    ignoreRulesRefused: count(ignore?.refused),
    analyzers: analyzers.flatMap((value) => {
      const analyzer = record(value);
      return typeof analyzer?.id === "string" ? [`${analyzer.id}@v${analyzer.version ?? "?"}`] : [];
    }),
    graphSummary:
      graphStrategy && graphTotals
        ? `${count(graphTotals.files) ?? 0} files · ${count(graphTotals.edges) ?? 0} edges · ${count(graphTotals.symbols) ?? 0} symbols (${graphStrategy})`
        : null,
    historySummary:
      gitAvailable === true && gitCommits !== null
        ? `${gitCommits} commits · ${gitBucketUnit ?? "auto"} buckets${history?.used_first_parent ? " (first-parent)" : ""}`
        : gitAvailable === false
          ? "Not a Git repository (Import Depth river active)"
          : null,
  };
}
