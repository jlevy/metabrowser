// Code Analysis folder view DOM controller and MetabrowserSurfaceStore lifecycle.
//
// Owns:
// - on-demand stylesheet loading (`code-analysis.css`, zero eager folder bytes),
// - control bar (`Exclude` default | `Include` | `Only`, `Allocated` | `Apparent`,
//   `Changed` | `Modified`, refresh, and provenance readout),
// - Band 1 KPI summary ribbon,
// - Band 2 visualization host slot (plugged in by Stage 2.2 / 2.3),
// - Band 3 complete sortable FDU breakdown tables with cross-filtering and click-to-open,
// - live `mb.onInventoryChange` debounced refresh with `suspend()` / `resume()` / `dispose()`.

import {
  buildAgeBandRows,
  buildClassificationRows,
  buildCodeLanguageRows,
  buildDiagnosticsModel,
  buildDocumentRows,
  buildKpiCards,
  buildRankedFileRows,
  buildTreeRows,
  CLASSIFICATION_TABS,
  createInitialState,
  FILES_TABS,
  formatAgeSeconds,
  formatBytes,
  formatCount,
  formatPercent,
  graphParams,
  hasSourceFiles,
  IGNORED_OPTIONS,
  normalizeFolderPath,
  reportParams,
  SIZE_OPTIONS,
  TIME_OPTIONS,
  withControl,
  withDirFilter,
  withLanguageFilter,
  withTableSort,
} from "./code-analysis-model.js";

/** @type {Promise<void> | null} */
let stylesLoading = null;

/** Debounce delay before re-querying fdu after an inventory change event. */
const INVENTORY_REFRESH_DEBOUNCE_MS = 400;

/**
 * Load `code-analysis.css` once on demand. Resolves even on error so the view still reads.
 *
 * @param {Document} [doc]
 * @returns {Promise<void>}
 */
export function ensureCodeAnalysisStyles(doc = document) {
  if (!doc?.head || typeof doc.createElement !== "function") {
    return Promise.resolve();
  }
  if (!stylesLoading) {
    stylesLoading = new Promise((resolve) => {
      const link = doc.createElement("link");
      link.rel = "stylesheet";
      link.href = new URL("./code-analysis.css", import.meta.url).href;
      link.addEventListener("load", () => resolve(), { once: true });
      link.addEventListener("error", () => resolve(), { once: true });
      doc.head.append(link);
    });
  }
  return stylesLoading;
}

/**
 * Build a DOM element cleanly with attributes and children (works in both real browsers
 * and the lightweight browserless FakeElement DOM).
 *
 * @param {Document} doc
 * @param {string} tag
 * @param {Record<string, string | boolean | null | undefined>} [attrs]
 * @param {...(Node | string | null | undefined)} children
 * @returns {HTMLElement}
 */
function el(doc, tag, attrs = {}, ...children) {
  const node = doc.createElement(tag);
  for (const [key, val] of Object.entries(attrs)) {
    if (val === undefined || val === null || val === false) {
      continue;
    }
    if (key === "class") {
      node.className = String(val);
    } else if (key === "text") {
      node.textContent = String(val);
    } else if (val === true) {
      node.setAttribute(key, "");
    } else {
      node.setAttribute(key, String(val));
    }
  }
  for (const child of children) {
    if (child === null || child === undefined) {
      continue;
    }
    if (typeof child === "string") {
      node.append(child);
    } else {
      node.append(child);
    }
  }
  return node;
}

/**
 * Look up a theme-consistent OKLCH swatch color via the public SDK.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} key
 * @param {Document} doc
 * @returns {string}
 */
function swatchColor(mb, key, doc) {
  const fn = mb?.fileTypes?.distributionColor;
  if (typeof fn === "function") {
    const entry = fn(key);
    if (entry && typeof entry === "object") {
      const isDark = doc?.documentElement?.getAttribute?.("data-theme") === "dark";
      return isDark ? entry.dark : entry.light;
    }
  }
  return "var(--muted)";
}

/**
 * Extract a calm reader message from a failed plugin data request.
 *
 * @param {unknown} error
 * @returns {string}
 */
function errorMessage(error) {
  const payload = /** @type {{ payload?: { error?: unknown, detail?: unknown } }} */ (error)
    ?.payload;
  if (typeof payload?.detail === "string" && payload.detail) {
    return payload.detail;
  }
  if (typeof payload?.error === "string" && payload.error) {
    return payload.error;
  }
  return "Could not run Code Analysis for this folder.";
}

/**
 * @typedef {(servedPath: string, opts?: { source?: boolean, line?: number, endLine?: number }) => void} OpenPath
 * @typedef {{ report: Record<string, any> | null, graph: Record<string, any> | null, state: import("./code-analysis-model.js").CodeAnalysisState }} PlateData
 * @typedef {{
 *   mount: (host: HTMLElement, hooks: {
 *     onOpenPath: OpenPath,
 *     onFilterLanguage: (lang: string | null) => void,
 *     onSelectVizMode: (mode: import("./code-analysis-model.js").VizMode) => void,
 *   }) => {
 *     update: (data: PlateData) => void,
 *     suspend?: () => void,
 *     resume?: () => void,
 *     dispose: () => void,
 *   }
 * }} CodeAnalysisVizBridge
 */

/**
 * Mount the interactive Code Analysis tab inside *container*.
 *
 * Returns a `MetabrowserSurfaceStore` lifecycle handle (`suspend`, `resume`, `dispose`,
 * `refresh`).
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{ doc?: Document, vizBridge?: CodeAnalysisVizBridge | null, loadGraph?: boolean }} [options]
 */
export function mountCodeAnalysisView(container, ctx, mb, options = {}) {
  const doc = options.doc ?? container.ownerDocument ?? document;
  void ensureCodeAnalysisStyles(doc);

  let currentPath = normalizeFolderPath(ctx?.path);
  let state = createInitialState();
  /** @type {{ query: string, report: Record<string, any>, graph: Record<string, any> | null } | null} */
  let result = null;
  /** @type {string | null} */
  let loadError = null;
  /** @type {{ text: string, command?: string | null, url?: string | null } | null} */
  let loadRemedy = null;
  let loading = true;
  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let requestSeq = 0;
  /** @type {AbortController | null} */
  let activeAbort = null;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let debounceTimer = null;

  container.textContent = "";
  const root = el(doc, "div", { class: "ca-root" });
  const controlBar = el(doc, "div", {
    class: "ca-controls",
    role: "toolbar",
    "aria-label": "Code analysis controls",
  });
  const statusRegion = el(doc, "div", { class: "ca-status-region" });
  const kpiRegion = el(doc, "section", { class: "ca-kpi-ribbon", "aria-label": "Summary metrics" });
  const vizSlot = el(doc, "section", { class: "ca-viz-slot", hidden: true });
  const filterStrip = el(doc, "div", { class: "ca-filter-strip", hidden: true });
  const tablesRegion = el(doc, "div", { class: "ca-tables-region" });

  root.append(controlBar, statusRegion, kpiRegion, vizSlot, filterStrip, tablesRegion);
  container.append(root);

  /** @param {string} servedPath @param {{ source?: boolean, line?: number, endLine?: number }} [navOpts] */
  function openServedPath(servedPath, navOpts) {
    if (!mb?.navigation?.open) {
      return;
    }
    if (navOpts?.line) {
      const fragment =
        navOpts.endLine && navOpts.endLine > navOpts.line
          ? `L${navOpts.line}-L${navOpts.endLine}`
          : `L${navOpts.line}`;
      void mb.navigation.open({ path: servedPath, fragment }, { viewId: "source" });
      return;
    }
    if (navOpts?.source) {
      void mb.navigation.open({ path: servedPath, query: "plain=1" });
    } else {
      void mb.navigation.open({ path: servedPath });
    }
  }

  /** @type {ReturnType<CodeAnalysisVizBridge["mount"]> | null} */
  let vizHandle = null;
  if (options.vizBridge) {
    vizHandle = options.vizBridge.mount(vizSlot, {
      onOpenPath: openServedPath,
      onFilterLanguage(lang) {
        state = withLanguageFilter(state, lang);
        renderBody();
      },
      onSelectVizMode(mode) {
        state = withControl(state, { vizMode: mode });
        renderVisualization();
      },
    });
  }

  /**
   * Render an exclusive choice through the shared `mb.filterControls` chip family so
   * ARIA roles, roving tabindex, arrow keys, and hover/focus states match the shell.
   *
   * @param {string} key
   * @param {string} groupLabel
   * @param {ReadonlyArray<{ value: string, label: string }>} items
   * @param {string} active
   */
  function renderChipGroup(key, groupLabel, items, active) {
    const slot = el(doc, "span", { class: "ca-chip-slot" });
    const fc = mb?.filterControls;
    if (fc && typeof fc.groupHtml === "function") {
      slot.innerHTML = fc.groupHtml({
        key,
        select: "one",
        layout: "joined",
        label: groupLabel,
        options: items.map((item) => ({ value: item.value, label: item.label })),
        value: active,
      });
    }
    return slot;
  }

  const unbindControls =
    mb?.filterControls && typeof mb.filterControls.bind === "function"
      ? mb.filterControls.bind(root, {
          onChange(key, value) {
            if (key === "ca-ignored" && value !== state.ignored) {
              state = withControl(state, {
                ignored: /** @type {import("./code-analysis-model.js").IgnoredMode} */ (value),
              });
              void fetchData({ fresh: false });
            } else if (key === "ca-size" && value !== state.size) {
              state = withControl(state, {
                size: /** @type {import("./code-analysis-model.js").SizeMode} */ (value),
              });
              void fetchData({ fresh: false });
            } else if (key === "ca-time" && value !== state.time) {
              state = withControl(state, {
                time: /** @type {import("./code-analysis-model.js").TimeMode} */ (value),
              });
              void fetchData({ fresh: false });
            } else if (key === "ca-classification" && value !== state.classificationTab) {
              state = withControl(state, {
                classificationTab:
                  /** @type {import("./code-analysis-model.js").ClassificationTab} */ (value),
              });
              renderTables();
            } else if (key === "ca-files" && value !== state.filesTab) {
              state = withControl(state, {
                filesTab: /** @type {import("./code-analysis-model.js").FilesTab} */ (value),
              });
              renderTables();
            } else if (key === "ca-viz-mode" && value !== state.vizMode) {
              state = withControl(state, {
                vizMode: /** @type {import("./code-analysis-model.js").VizMode} */ (value),
              });
              renderVisualization();
            }
          },
        })
      : null;

  const refreshBtn = el(doc, "button", {
    type: "button",
    class: "btn ca-refresh-btn",
    text: "Refresh",
  });
  refreshBtn.addEventListener("click", () => {
    void fetchData({ fresh: true });
  });

  function renderControls() {
    const restore = mb.filterControls?.keepFocus?.(controlBar);
    const focusedRefresh = doc.activeElement === refreshBtn;
    controlBar.textContent = "";
    controlBar.append(
      renderChipGroup("ca-ignored", "Ignored files", IGNORED_OPTIONS, state.ignored),
      renderChipGroup("ca-size", "Size basis", SIZE_OPTIONS, state.size),
      renderChipGroup("ca-time", "Time clock", TIME_OPTIONS, state.time),
    );

    const metaWrap = el(doc, "div", { class: "ca-controls-right" });
    if (result) {
      const diag = buildDiagnosticsModel(result.report, result.graph);
      const sourceText =
        diag.source === "warm_revalidate" ? "reused" : diag.source.replace(/_/g, " ");
      metaWrap.append(
        el(doc, "span", {
          class: "ca-provenance",
          text: `${diag.generator} · ${sourceText}${diag.complete ? "" : " · partial"}`,
        }),
      );
    }
    metaWrap.append(refreshBtn);
    controlBar.append(metaWrap);
    if (focusedRefresh) {
      refreshBtn.focus();
    } else {
      restore?.();
    }
  }

  /**
   * Build a sortable table header button.
   *
   * @param {string} tableId
   * @param {string} key
   * @param {string} label
   * @param {boolean} numeric
   * @param {"asc" | "desc"} [defaultDir]
   */
  function sortHeader(tableId, key, label, numeric, defaultDir = "desc") {
    const active = state.sortBy[tableId];
    const isSorted = active?.key === key;
    const arrow = isSorted ? (active.dir === "asc" ? " ↑" : " ↓") : "";
    const btn = el(doc, "button", {
      type: "button",
      class: isSorted ? "ca-sort-btn is-sorted" : "ca-sort-btn",
      text: `${label}${arrow}`,
    });
    btn.addEventListener("click", () => {
      state = withTableSort(state, tableId, key, defaultDir);
      renderTables();
    });
    return el(
      doc,
      "th",
      {
        class: numeric ? "ca-num" : undefined,
        "aria-sort": isSorted ? (active.dir === "asc" ? "ascending" : "descending") : "none",
      },
      btn,
    );
  }

  /** @param {string} colorKey @param {string} labelText */
  function swatchLabel(colorKey, labelText) {
    const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
    swatch.style.backgroundColor = swatchColor(mb, colorKey, doc);
    return el(
      doc,
      "span",
      { class: "ca-swatch-label" },
      swatch,
      el(doc, "span", { text: labelText }),
    );
  }

  function renderFilterStrip() {
    filterStrip.textContent = "";
    if (!result || (!state.filterLanguage && state.filterDir === null)) {
      filterStrip.hidden = true;
      return;
    }
    filterStrip.hidden = false;
    filterStrip.append(el(doc, "span", { class: "ca-filter-heading", text: "Filtered by:" }));
    if (state.filterLanguage) {
      const chip = el(doc, "button", {
        type: "button",
        class: "chip ca-filter-chip",
        text: `Language: ${state.filterLanguage} (clear)`,
      });
      chip.addEventListener("click", () => {
        state = withLanguageFilter(state, null);
        renderBody();
      });
      filterStrip.append(chip);
    }
    if (state.filterDir !== null) {
      const label = state.filterDir || "(root)";
      const chip = el(doc, "button", {
        type: "button",
        class: "chip ca-filter-chip",
        text: `Folder: ${label} (clear)`,
      });
      chip.addEventListener("click", () => {
        state = withDirFilter(state, null);
        renderBody();
      });
      filterStrip.append(chip);
    }
  }

  function renderKpis() {
    kpiRegion.textContent = "";
    if (!result) {
      return;
    }
    for (const card of buildKpiCards(result.report, result.graph, state)) {
      kpiRegion.append(
        el(
          doc,
          "div",
          {
            class: card.tone === "warning" ? "ca-kpi-card is-warning" : "ca-kpi-card",
            "data-kpi": card.id,
          },
          el(doc, "div", { class: "ca-kpi-label", text: card.label }),
          el(doc, "div", { class: "ca-kpi-value", text: card.value }),
          el(doc, "div", { class: "ca-kpi-detail", text: card.detail }),
        ),
      );
    }
  }

  function renderTables() {
    tablesRegion.textContent = "";
    if (!result) {
      return;
    }
    const { report, graph } = result;

    // 1. Code by Language (`code` view)
    const codeModel = buildCodeLanguageRows(report, state);
    const codeSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "code" },
      el(doc, "h2", { class: "section-heading", text: "Code by Language" }),
    );
    if (!codeModel.rows.length) {
      codeSection.append(
        el(doc, "p", { class: "ca-empty", text: "No analyzed source files in this selection." }),
      );
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            sortHeader("code", "language", "Language", false, "asc"),
            sortHeader("code", "sourceFiles", "Files", true),
            sortHeader("code", "codeLines", "Code", true),
            sortHeader("code", "commentLines", "Comments", true),
            sortHeader("code", "blankLines", "Blank", true),
            sortHeader("code", "share", "Share", true),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of codeModel.rows) {
        const active = state.filterLanguage === row.language;
        const langBtn = el(
          doc,
          "button",
          {
            type: "button",
            class: active ? "ca-link-btn is-selected" : "ca-link-btn",
            "data-selected": active ? "true" : undefined,
          },
          swatchLabel(row.language, row.language),
        );
        langBtn.addEventListener("click", () => {
          state = withLanguageFilter(state, row.language);
          renderBody();
        });
        const shareBar = el(doc, "span", { class: "ca-inline-bar" });
        const fill = el(doc, "span", { class: "ca-inline-bar-fill" });
        fill.style.width = `${Math.max(0, Math.min(100, row.share * 100)).toFixed(1)}%`;
        fill.style.backgroundColor = swatchColor(mb, row.language, doc);
        shareBar.append(fill);

        tbody.append(
          el(
            doc,
            "tr",
            { class: active ? "is-selected" : undefined },
            el(doc, "td", {}, langBtn),
            el(doc, "td", { class: "ca-num", text: formatCount(row.sourceFiles) }),
            el(doc, "td", { class: "ca-num ca-strong", text: formatCount(row.codeLines) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.commentLines) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.blankLines) }),
            el(
              doc,
              "td",
              { class: "ca-num ca-share-cell" },
              shareBar,
              el(doc, "span", { text: formatPercent(row.share) }),
            ),
          ),
        );
      }
      tbody.append(
        el(
          doc,
          "tr",
          { class: "ca-total-row" },
          el(doc, "td", { text: "Total" }),
          el(doc, "td", { class: "ca-num", text: formatCount(codeModel.total.sourceFiles) }),
          el(doc, "td", { class: "ca-num", text: formatCount(codeModel.total.codeLines) }),
          el(doc, "td", { class: "ca-num", text: formatCount(codeModel.total.commentLines) }),
          el(doc, "td", { class: "ca-num", text: formatCount(codeModel.total.blankLines) }),
          el(doc, "td", { class: "ca-num", text: "100.0%" }),
        ),
      );
      table.append(tbody);
      codeSection.append(table);
    }
    tablesRegion.append(codeSection);

    // 2. Documents (`documents` view)
    const docsModel = buildDocumentRows(report, state);
    const docsSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "documents" },
      el(doc, "h2", { class: "section-heading", text: "Documents" }),
    );
    if (!docsModel.rows.length) {
      docsSection.append(
        el(doc, "p", { class: "ca-empty", text: "No prose documents in this selection." }),
      );
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            sortHeader("documents", "id", "Format", false, "asc"),
            sortHeader("documents", "files", "Files", true),
            sortHeader("documents", "words", "Words", true),
            sortHeader("documents", "paragraphs", "Paragraphs", true),
            sortHeader("documents", "pages", "Pages", true),
            sortHeader("documents", "size", "Size", true),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of docsModel.rows) {
        tbody.append(
          el(
            doc,
            "tr",
            {},
            el(doc, "td", {}, swatchLabel(row.id, row.id)),
            el(doc, "td", { class: "ca-num", text: formatCount(row.files) }),
            el(doc, "td", { class: "ca-num ca-strong", text: formatCount(row.words) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.paragraphs) }),
            el(doc, "td", { class: "ca-num", text: row.pages.toFixed(1) }),
            el(doc, "td", { class: "ca-num", text: formatBytes(row.size) }),
          ),
        );
      }
      table.append(tbody);
      docsSection.append(table);
    }
    tablesRegion.append(docsSection);

    // 3. Directory Tree & Type-Mix (`tree` view)
    const treeRows = buildTreeRows(report, state);
    const treeSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "tree" },
      el(doc, "h2", { class: "section-heading", text: "Directory Tree & Type-Mix" }),
    );
    if (!treeRows.length) {
      treeSection.append(
        el(doc, "p", { class: "ca-empty", text: "No directories in this selection." }),
      );
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            el(doc, "th", { text: "Folder" }),
            el(doc, "th", { class: "ca-num", text: "Files" }),
            el(doc, "th", { class: "ca-num", text: "Size" }),
            el(doc, "th", { class: "ca-num", text: "Code" }),
            el(doc, "th", { class: "ca-num", text: "Age" }),
            el(doc, "th", { text: "Type Mix" }),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of treeRows) {
        const nameCell = el(doc, "td");
        nameCell.style.paddingInlineStart = `${row.depth * 16 + 8}px`;
        if (row.path) {
          const openBtn = el(doc, "button", {
            type: "button",
            class: "ca-link-btn",
            text: row.kind === "dir" ? `${row.name}/` : row.name,
          });
          openBtn.addEventListener("click", () => {
            openServedPath(row.servedPath);
          });
          nameCell.append(openBtn);
        } else {
          nameCell.append(el(doc, "span", { class: "ca-strong", text: "." }));
        }

        const mixBar = el(doc, "div", { class: "ca-mix-bar" });
        for (const seg of row.typeMix) {
          const part = el(doc, "span", {
            class: "ca-mix-seg",
            title: `${seg.fileType}: ${formatCount(seg.files)} files (${formatPercent(seg.share)})`,
          });
          part.style.width = `${Math.max(2, seg.share * 100).toFixed(1)}%`;
          part.style.backgroundColor = swatchColor(mb, seg.fileType, doc);
          mixBar.append(part);
        }

        tbody.append(
          el(
            doc,
            "tr",
            {},
            nameCell,
            el(doc, "td", { class: "ca-num", text: formatCount(row.files) }),
            el(doc, "td", { class: "ca-num", text: formatBytes(row.size) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.codeLines) }),
            el(doc, "td", { class: "ca-num", text: formatAgeSeconds(row.ageSeconds) }),
            el(doc, "td", {}, mixBar),
          ),
        );
      }
      table.append(tbody);
      treeSection.append(table);
    }
    tablesRegion.append(treeSection);

    // 4. Classification Switcher (`languages` | `families` | `types` | `extensions`)
    const clsRows = buildClassificationRows(report, state);
    const clsHeader = el(
      doc,
      "div",
      { class: "ca-section-head" },
      el(doc, "h2", { class: "section-heading", text: "Classification" }),
      renderChipGroup(
        "ca-classification",
        "Classification breakdown",
        CLASSIFICATION_TABS,
        state.classificationTab,
      ),
    );
    const clsSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "classification" },
      clsHeader,
    );
    if (!clsRows.length) {
      clsSection.append(
        el(doc, "p", { class: "ca-empty", text: "No classified files in this selection." }),
      );
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            sortHeader("classification", "label", "Category", false, "asc"),
            sortHeader("classification", "files", "Files", true),
            sortHeader("classification", "size", "Size", true),
            sortHeader("classification", "codeLines", "Code", true),
            sortHeader("classification", "share", "Share", true),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of clsRows) {
        tbody.append(
          el(
            doc,
            "tr",
            {},
            el(doc, "td", {}, swatchLabel(row.id, row.label)),
            el(doc, "td", { class: "ca-num", text: formatCount(row.files) }),
            el(doc, "td", { class: "ca-num", text: formatBytes(row.size) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.codeLines) }),
            el(doc, "td", { class: "ca-num", text: formatPercent(row.share) }),
          ),
        );
      }
      table.append(tbody);
      clsSection.append(table);
    }
    tablesRegion.append(clsSection);

    // 5. Largest & Recent Files (`largest` | `recent`)
    const rankedModel = buildRankedFileRows(report, state);
    const filesHeader = el(
      doc,
      "div",
      { class: "ca-section-head" },
      el(doc, "h2", { class: "section-heading", text: "Largest & Recent Files" }),
      renderChipGroup("ca-files", "Ranked file list", FILES_TABS, state.filesTab),
    );
    const filesSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "files" },
      filesHeader,
    );
    if (!rankedModel.rows.length) {
      filesSection.append(
        el(doc, "p", { class: "ca-empty", text: "No files match the current filter." }),
      );
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            sortHeader("files", "path", "Path", false, "asc"),
            sortHeader("files", "fileType", "Type", false, "asc"),
            sortHeader("files", "size", "Size", true),
            sortHeader("files", "codeLines", "Code", true),
            sortHeader("files", "ageSeconds", "Age", true, "asc"),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of rankedModel.rows) {
        const openBtn = el(doc, "button", {
          type: "button",
          class: "ca-link-btn",
          text: row.path,
        });
        openBtn.addEventListener("click", () => {
          openServedPath(row.servedPath);
        });
        tbody.append(
          el(
            doc,
            "tr",
            {},
            el(doc, "td", {}, openBtn),
            el(doc, "td", {}, swatchLabel(row.fileType, row.fileType)),
            el(doc, "td", { class: "ca-num", text: formatBytes(row.size) }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.codeLines) }),
            el(doc, "td", { class: "ca-num", text: formatAgeSeconds(row.ageSeconds) }),
          ),
        );
      }
      table.append(tbody);
      filesSection.append(table);
    }
    tablesRegion.append(filesSection);

    // 6. Age Distribution (`ages` view)
    const ageRows = buildAgeBandRows(report, state);
    const agesSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "ages" },
      el(doc, "h2", { class: "section-heading", text: "Age Distribution" }),
    );
    if (!ageRows.length) {
      agesSection.append(el(doc, "p", { class: "ca-empty", text: "No file age bands reported." }));
    } else {
      const table = el(doc, "table", { class: "ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            el(doc, "th", { text: "Band" }),
            el(doc, "th", { class: "ca-num", text: "Files" }),
            el(doc, "th", { class: "ca-num", text: "Size" }),
            el(doc, "th", { class: "ca-num", text: "Share" }),
            el(doc, "th", { class: "ca-num", text: "Cumulative" }),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of ageRows) {
        tbody.append(
          el(
            doc,
            "tr",
            {},
            el(doc, "td", { text: row.band }),
            el(doc, "td", { class: "ca-num", text: formatCount(row.files) }),
            el(doc, "td", { class: "ca-num", text: formatBytes(row.size) }),
            el(doc, "td", { class: "ca-num", text: formatPercent(row.share) }),
            el(doc, "td", { class: "ca-num", text: formatPercent(row.cumulativeShare) }),
          ),
        );
      }
      table.append(tbody);
      agesSection.append(table);
    }
    tablesRegion.append(agesSection);

    // 7. Coverage & Diagnostics disclosure
    const diag = buildDiagnosticsModel(report, graph);
    const details = el(doc, "details", {
      class: "ca-diagnostics",
      open: state.diagnosticsOpen ? true : undefined,
    });
    const summary = el(doc, "summary", {
      class: "ca-diagnostics-summary",
      text: `Coverage & Diagnostics (${diag.complete ? "complete" : "partial"} · ${formatCount(diag.ignoreFilesApplied)} .gitignore files)`,
    });
    details.addEventListener("toggle", () => {
      state = withControl(state, {
        diagnosticsOpen: Boolean(/** @type {HTMLDetailsElement} */ (details).open),
      });
    });
    const dl = el(doc, "dl", { class: "ca-diag-list" });
    /** @param {string} term @param {string} desc */
    const addDiag = (term, desc) => {
      dl.append(el(doc, "dt", { text: term }), el(doc, "dd", { text: desc }));
    };
    addDiag("Generator", diag.generator);
    addDiag("Freshness", `${diag.source} (${diag.freshness})`);
    addDiag(
      "Ignore rules",
      `${formatCount(diag.ignoreFilesApplied)} files · ${formatCount(diag.ignoreRulesCount)} rules · ${formatCount(diag.ignoreRulesRefused)} refused`,
    );
    if (diag.analyzers.length) {
      addDiag("Analyzers", diag.analyzers.join(", "));
    }
    if (diag.graphStrategy) {
      addDiag(
        "Graph extraction",
        `${diag.graphStrategy} · ${diag.graphComplete ? "complete" : "partial"} · ${formatCount(diag.graphAdmitted)} admitted files`,
      );
    }
    if (diag.errorsCount > 0) {
      addDiag("Walk errors", formatCount(diag.errorsCount));
    }
    for (const note of diag.graphNotes) {
      addDiag("Note", note);
    }
    details.append(summary, dl);
    tablesRegion.append(details);
  }

  function renderStatus() {
    statusRegion.textContent = "";
    if (loading && !result) {
      if (typeof mb?.createLoadingProgress === "function") {
        statusRegion.append(mb.createLoadingProgress("missing", "Running Code Analysis…", doc));
      } else {
        statusRegion.append(
          el(doc, "div", { class: "ca-empty", role: "status", text: "Running Code Analysis…" }),
        );
      }
      return;
    }
    if (loadError) {
      const notice = el(
        doc,
        "div",
        { class: "notice", "data-severity": "warning", role: "status" },
        el(doc, "p", { text: loadError }),
      );
      if (loadRemedy) {
        const remedyText = loadRemedy.command
          ? `${loadRemedy.text} Run: ${loadRemedy.command}`
          : loadRemedy.text;
        notice.append(el(doc, "p", { class: "ca-remedy", text: remedyText }));
      }
      statusRegion.append(notice);
    }
  }

  function renderVisualization() {
    const losingBrowser =
      result &&
      doc.activeElement?.closest(".ca-source-browser") &&
      !hasSourceFiles(result.report, result.graph);
    if ((!result || losingBrowser) && vizSlot.contains(doc.activeElement)) {
      refreshBtn.focus();
    }
    vizSlot.hidden = !vizHandle || !result;
    vizHandle?.update({ report: result?.report ?? null, graph: result?.graph ?? null, state });
  }

  function renderBody() {
    renderControls();
    renderStatus();
    renderKpis();
    renderFilterStrip();
    renderVisualization();
    renderTables();
  }

  /** @param {{ fresh?: boolean }} [opts] */
  async function fetchData(opts = {}) {
    if (disposed) {
      return;
    }
    activeAbort?.abort();
    const controller = new AbortController();
    activeAbort = controller;
    const seq = ++requestSeq;
    loading = true;
    loadError = null;
    loadRemedy = null;

    const params = reportParams(currentPath, state, {
      includeFiles: Boolean(options.vizBridge),
      fresh: opts.fresh,
    });
    // A refresh may keep the matching population on screen while it runs. A new
    // selection retires the whole projection, including chart hit targets, at once.
    const query = JSON.stringify({ ...params, fresh: undefined });
    if (result?.query !== query) {
      result = null;
      renderBody();
    } else {
      renderStatus();
    }
    const shouldFetchGraph = options.loadGraph !== false;

    try {
      const reportPromise = mb.fetchPluginData("code-analysis", "report", params, {
        signal: controller.signal,
      });
      const graphPromise = shouldFetchGraph
        ? mb
            .fetchPluginData(
              "code-analysis",
              "graph",
              graphParams(currentPath, state, { fresh: opts.fresh }),
              { signal: controller.signal },
            )
            .catch(() => null)
        : Promise.resolve(null);

      const [nextReport, nextGraph] = await Promise.all([reportPromise, graphPromise]);
      if (disposed || seq !== requestSeq) {
        return;
      }
      result = {
        query,
        report: /** @type {Record<string, any>} */ (nextReport),
        graph: /** @type {Record<string, any> | null} */ (nextGraph),
      };
      if (shouldFetchGraph && !result.graph) {
        loadError = "Could not load the dependency graph. Choose Refresh to try again.";
      }
      loading = false;
      renderBody();
    } catch (err) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      loading = false;
      result = null;
      loadError = errorMessage(err);
      renderBody();
      // Probe status for an actionable install/upgrade remedy without failing the UI.
      try {
        const st = /** @type {Record<string, any>} */ (
          await mb.fetchPluginData(
            "code-analysis",
            "status",
            { fresh: "1" },
            { signal: controller.signal },
          )
        );
        if (!disposed && seq === requestSeq && st?.remedy && typeof st.remedy === "object") {
          loadRemedy = st.remedy;
          renderStatus();
        }
      } catch (_ignored) {
        // Keep primary error message when status cannot be reached.
      }
    }
  }

  function scheduleInventoryRefresh() {
    if (disposed) {
      return;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    if (debounceTimer !== null) {
      clearTimeout(debounceTimer);
    }
    debounceTimer = setTimeout(() => {
      debounceTimer = null;
      if (!disposed && !suspended) {
        void fetchData({ fresh: true });
      }
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  }

  const unsubscribeInventory =
    typeof mb?.onInventoryChange === "function"
      ? mb.onInventoryChange(() => {
          scheduleInventoryRefresh();
        })
      : null;

  void fetchData({ fresh: false });

  return Object.freeze({
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
        dirtyWhileSuspended = true;
      }
      vizHandle?.suspend?.();
      mb?.tooltip?.hide?.(container);
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      vizHandle?.resume?.();
      if (dirtyWhileSuspended) {
        dirtyWhileSuspended = false;
        void fetchData({ fresh: true });
      }
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      suspended = false;
      activeAbort?.abort();
      activeAbort = null;
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      unsubscribeInventory?.();
      unbindControls?.();
      vizHandle?.dispose();
      vizHandle = null;
      mb?.tooltip?.hide?.(container);
    },
    /** @param {MetabrowserPublicRenderContext} next */
    async refresh(next) {
      if (disposed) {
        return false;
      }
      currentPath = normalizeFolderPath(next?.path);
      if (suspended) {
        dirtyWhileSuspended = true;
        return true;
      }
      await fetchData({ fresh: true });
      return true;
    },
  });
}
