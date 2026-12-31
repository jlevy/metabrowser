// Browserless projections for the report-only Code tab. Line counts always come
// from measured code analysis; physical lines and file sizes are never substitutes.

/** @typedef {"exclude" | "include"} IgnoredMode */
/** @typedef {{ ignored: IgnoredMode, diagnosticsOpen: boolean }} CodeAnalysisState */

/** @type {Readonly<CodeAnalysisState>} */
export const DEFAULT_STATE = Object.freeze({ ignored: "exclude", diagnosticsOpen: false });

/** Match the Files and Overview size and time bases. */
export const UI_SIZE_MODE = "apparent";
export const UI_TIME_MODE = "modified";

/** Presentation bound for the short folder list, rather than a claim about omitted paths. */
const FOLDER_ROW_LIMIT = 5;
/** Convert a fraction to the percentage the table displays. */
const PERCENT_SCALE = 100;
/** @typedef {MetabrowserPublicSdk["formatInteger"]} FormatInteger */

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
 * Request only the report projection: no full file membership or dependency graph.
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
    include_files: "0",
  };
  return options.fresh ? { ...params, fresh: "1" } : params;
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

/**
 * One static language table, ordered by measured source lines with unknowns last.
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
    return {
      language: typeof language?.language === "string" ? language.language : "unknown",
      ...counts,
      share,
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

/** FDU identifiers that differ from the shared file-family registry. */
const FAMILY_ALIASES = Object.freeze(
  /** @type {Readonly<Record<string, string>>} */ ({
    c: "c-cpp",
    cpp: "c-cpp",
    "c++": "c-cpp",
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

/** @param {Record<string, unknown> | null} report */
export function buildDiagnosticsModel(report) {
  const provenance = record(report?.provenance);
  const ignore = record(report?.ignore_rules);
  const analysis = record(report?.analysis);
  const analyzers = Array.isArray(analysis?.analyzers) ? analysis.analyzers : [];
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
  };
}
