// Code Analysis folder view DOM controller and MetabrowserSurfaceStore lifecycle.
//
// Owns:
// - on-demand stylesheet loading (`code-analysis.css`, zero eager folder bytes),
// - simplified control bar (`Show ignored` checkbox matching Files/Overview/Treemap,
//   defaulting to excluded, plus calm provenance readout; refreshes via the shell's
//   single navigation Refresh button and live `mb.onInventoryChange`),
// - Band 1 KPI summary ribbon,
// - Band 2 visualization host slot (`viz-stage.js`),
// - Band 3 sortable `.data-grid` FDU breakdown tables with cross-filtering, shared
//   `mb.ageLabel` freshness colors, clickable file links, and diagnostics disclosure,
// - live `mb.onInventoryChange` debounced refresh with `suspend()` / `resume()` / `dispose()`.

import {
  buildAgeBandRows,
  buildClassificationDetail,
  buildClassificationRows,
  buildCodeLanguageRows,
  buildDiagnosticsModel,
  buildDocumentDetail,
  buildDocumentRows,
  buildFileRowDetail,
  buildKpiCards,
  buildLanguageDetail,
  buildRankedFileRows,
  buildTreeRowDetail,
  buildTreeRows,
  CLASSIFICATION_TABS,
  createInitialState,
  FILES_TABS,
  formatAgeSeconds,
  formatBytes,
  formatCount,
  formatPercent,
  graphParams,
  normalizeFolderPath,
  reportParams,
  resolveDistributionColorEntry,
  withControl,
  withDirFilter,
  withLanguageFilter,
  withTableSort,
} from "./code-analysis-model.js";

/** @type {Promise<void> | null} */
let stylesLoading = null;

/** Debounce delay before re-querying fdu after an inventory change event. */
const INVENTORY_REFRESH_DEBOUNCE_MS = 400;

let diagnosticsIdSeq = 0;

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
    node.append(child);
  }
  return node;
}

/** @param {string} text */
function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * Apply Metabrowser's theme-reactive `.mb-distribution-mark` / `.mb-distribution-other`
 * color tokens directly onto a swatch or bar segment so language colors match Folder
 * Overview's file bars identically in both light and dark themes.
 *
 * @param {HTMLElement} node
 * @param {MetabrowserPublicSdk} mb
 * @param {string} rawKey
 */
function applyDistributionColor(node, mb, rawKey) {
  const entry = resolveDistributionColorEntry(mb, rawKey);
  if (entry) {
    node.classList?.add?.("mb-distribution-mark");
    node.setAttribute("data-distribution-key", entry.key);
    if (typeof node.style?.setProperty === "function") {
      node.style.setProperty("--mb-distribution-color-light", entry.light);
      node.style.setProperty("--mb-distribution-color-dark", entry.dark);
    } else if (node.style) {
      /** @type {Record<string, string>} */ (/** @type {unknown} */ (node.style))[
        "--mb-distribution-color-light"
      ] = entry.light;
      /** @type {Record<string, string>} */ (/** @type {unknown} */ (node.style))[
        "--mb-distribution-color-dark"
      ] = entry.dark;
    }
    return;
  }
  node.classList?.add?.("mb-distribution-other");
}

/**
 * Format a pure row detail model into calm `.tip-name` / `.tip-detail` HTML for
 * Metabrowser's single shared tooltip (`mb.tooltip.show`).
 *
 * @param {import("./code-analysis-model.js").RowDetailPopover} detail
 * @returns {string}
 */
function formatRowDetailHtml(detail) {
  const parts = [`<div class="tip-name">${escapeHtml(detail.title)}</div>`];
  for (const line of detail.lines) {
    parts.push(`<div class="tip-detail">${escapeHtml(line)}</div>`);
  }
  if (detail.actionHint) {
    parts.push(`<div class="tip-detail">${escapeHtml(detail.actionHint)}</div>`);
  }
  return parts.join("");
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
 * @typedef {{
 *   mount: (host: HTMLElement, hooks: {
 *     onOpenPath: (servedPath: string, opts?: { line?: number, endLine?: number }) => void,
 *     onFilterLanguage: (lang: string | null) => void,
 *     onSelectVizMode: (mode: import("./code-analysis-model.js").VizMode) => void,
 *   }) => {
 *     update: (data: { report: Record<string, any> | null, graph: Record<string, any> | null, state: import("./code-analysis-model.js").CodeAnalysisState }) => void,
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
  /** @type {Record<string, any> | null} */
  let report = null;
  /** @type {Record<string, any> | null} */
  let graph = null;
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
  const diagBodyId = `ca-diagnostics-body-${++diagnosticsIdSeq}`;
  const showIgnoredToggle = mb?.sourceKind?.() !== "git_revision";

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

  /** @param {string} servedPath @param {{ line?: number, endLine?: number }} [navOpts] */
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
    void mb.navigation.open({ path: servedPath });
  }

  /** @param {string} servedPath @param {string} label */
  function pathLink(servedPath, label) {
    const encoded = servedPath
      .split("/")
      .map((seg) => encodeURIComponent(seg))
      .join("/");
    const link = el(doc, "a", {
      class: "ca-path-link",
      href: `/view/${encoded}`,
      text: label,
    });
    link.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (
        mouse.defaultPrevented ||
        (mouse.button !== undefined && mouse.button !== 0) ||
        mouse.metaKey ||
        mouse.ctrlKey ||
        mouse.shiftKey ||
        mouse.altKey
      ) {
        return;
      }
      mouse.preventDefault();
      openServedPath(servedPath);
    });
    return link;
  }

  /**
   * Render a file or folder age through the single shared `mb.ageLabel` primitive so
   * freshness inks and exact-timestamp tooltips match Files, Overview, and Activity.
   *
   * @param {string | null} timeAt
   * @param {number | null} ageSeconds
   */
  function ageCell(timeAt, ageSeconds) {
    const td = el(doc, "td", { class: "data-num" });
    /** @type {number | null} */
    let epochSeconds = null;
    if (timeAt) {
      const parsed = Date.parse(timeAt);
      if (Number.isFinite(parsed)) {
        epochSeconds = parsed / 1000;
      }
    }
    if (epochSeconds === null && typeof ageSeconds === "number" && Number.isFinite(ageSeconds)) {
      epochSeconds = Math.floor(Date.now() / 1000 - Math.max(0, ageSeconds));
    }
    if (epochSeconds !== null && typeof mb?.ageLabel === "function") {
      const tip =
        typeof mb?.formatTimestamp === "function"
          ? mb.formatTimestamp(epochSeconds)
          : (timeAt ?? undefined);
      const node = mb.ageLabel(epochSeconds, {
        style: "compact",
        className: "ca-age",
        tip: tip || undefined,
      });
      if (node?.textContent) {
        td.append(node);
        return td;
      }
    }
    td.textContent = formatAgeSeconds(ageSeconds);
    return td;
  }

  /** @type {ReturnType<CodeAnalysisVizBridge["mount"]> | null} */
  let vizHandle = null;
  if (options.vizBridge) {
    vizSlot.hidden = false;
    vizHandle = options.vizBridge.mount(vizSlot, {
      onOpenPath: openServedPath,
      onFilterLanguage(lang) {
        state = withLanguageFilter(state, lang);
        renderBody();
      },
      onSelectVizMode(mode) {
        state = withControl(state, { vizMode: mode });
        vizHandle?.update({ report, graph, state });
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
          onToggle(key, checked) {
            if (key === "ca-include-ignored") {
              /** @type {import("./code-analysis-model.js").IgnoredMode} */
              const nextIgnored = checked ? "include" : "exclude";
              if (nextIgnored !== state.ignored) {
                state = withControl(state, { ignored: nextIgnored });
                void fetchData({ fresh: false });
              }
            }
          },
          onChange(key, value) {
            if (key === "ca-classification" && value !== state.classificationTab) {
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
              vizHandle?.update({ report, graph, state });
            }
          },
        })
      : null;

  function renderControls() {
    controlBar.textContent = "";
    const fc = mb?.filterControls;
    if (showIgnoredToggle && fc && typeof fc.checkHtml === "function") {
      const checkSlot = el(doc, "span", { class: "ca-chip-slot" });
      checkSlot.innerHTML = fc.checkHtml({
        key: "ca-include-ignored",
        label: "Show ignored",
        checked: state.ignored === "include",
      });
      controlBar.append(checkSlot);
    }

    if (report) {
      const diag = buildDiagnosticsModel(report, graph);
      const metaWrap = el(doc, "div", { class: "ca-controls-right" });
      metaWrap.append(
        el(doc, "span", {
          class: "ca-provenance",
          text: `${diag.generator}${diag.complete ? "" : " · partial"}`,
        }),
      );
      controlBar.append(metaWrap);
    }
  }

  /**
   * Build a sortable table header button with `--link` direction arrow matching
   * `docs/design-system-icons.md` and `builtin_plugins/table/`.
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
    const btn = el(
      doc,
      "button",
      {
        type: "button",
        class: isSorted ? "ca-sort-btn is-sorted" : "ca-sort-btn",
      },
      label,
      arrow
        ? el(doc, "span", { class: "ca-sort-arrow", "aria-hidden": "true", text: arrow })
        : null,
    );
    btn.addEventListener("click", () => {
      state = withTableSort(state, tableId, key, defaultDir);
      renderTables();
    });
    return el(
      doc,
      "th",
      {
        scope: "col",
        class: numeric ? "data-num" : undefined,
        "aria-sort": isSorted ? (active.dir === "asc" ? "ascending" : "descending") : "none",
      },
      btn,
    );
  }

  /** @param {string} colorKey @param {string} labelText */
  function swatchLabel(colorKey, labelText) {
    const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
    applyDistributionColor(swatch, mb, colorKey);
    return el(
      doc,
      "span",
      { class: "ca-swatch-label" },
      swatch,
      el(doc, "span", { text: labelText }),
    );
  }

  /**
   * Opt a `.data-grid` table row into hover highlighting ONLY when clicking the row acts
   * or hovering reveals extra analytics via `mb.tooltip.show`
   * (`docs/design-system.md`, "Hover Answers Only an Action").
   *
   * @param {HTMLElement} tr
   * @param {HTMLElement} anchor
   * @param {{
   *   detail?: import("./code-analysis-model.js").RowDetailPopover | null,
   *   onClick?: (() => void) | null,
   * }} opts
   */
  function decorateInteractiveRow(tr, anchor, opts) {
    const { detail, onClick } = opts;
    if (!detail && !onClick) {
      return;
    }
    tr.classList?.add?.("data-grid-row-interactive");
    if (onClick) {
      tr.classList?.add?.("ca-row-clickable");
      tr.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (
          mouse.defaultPrevented ||
          (mouse.button !== undefined && mouse.button !== 0) ||
          mouse.metaKey ||
          mouse.ctrlKey ||
          mouse.shiftKey ||
          mouse.altKey
        ) {
          return;
        }
        for (let cur = /** @type {any} */ (mouse.target); cur && cur !== tr; cur = cur.parentNode) {
          const tag = String(cur.localName ?? cur.tagName ?? "").toLowerCase();
          if (tag === "a" || tag === "button") {
            return;
          }
        }
        const selectedText = doc.defaultView?.getSelection?.()?.toString?.() ?? "";
        if (selectedText.length > 0) {
          return;
        }
        onClick();
      });
    }
    if (detail) {
      const html = formatRowDetailHtml(detail);
      let showingRowTip = false;
      tr.addEventListener("mouseover", (event) => {
        for (let cur = /** @type {any} */ (event.target); cur && cur !== tr; cur = cur.parentNode) {
          if (typeof cur.hasAttribute === "function" && cur.hasAttribute("data-tip-text")) {
            if (showingRowTip) {
              mb?.tooltip?.hide?.(tr);
              showingRowTip = false;
            }
            return;
          }
        }
        if (!showingRowTip) {
          mb?.tooltip?.show?.(html, anchor);
          showingRowTip = true;
        }
      });
      tr.addEventListener("mouseleave", () => {
        if (showingRowTip) {
          mb?.tooltip?.hide?.(tr);
          showingRowTip = false;
        }
      });
    }
  }

  /** @param {HTMLElement} table */
  function wrapTable(table) {
    return el(doc, "div", { class: "ca-table-wrap" }, table);
  }

  function renderFilterStrip() {
    filterStrip.textContent = "";
    if (!state.filterLanguage && state.filterDir === null) {
      filterStrip.hidden = true;
      return;
    }
    filterStrip.hidden = false;
    filterStrip.append(el(doc, "span", { class: "ca-filter-heading", text: "Filtered by" }));
    if (state.filterLanguage) {
      const chip = el(doc, "button", {
        type: "button",
        class: "chip ca-filter-chip",
        "data-active": "true",
        "aria-label": `Remove language filter: ${state.filterLanguage}`,
        text: `Language: ${state.filterLanguage}`,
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
        "data-active": "true",
        "aria-label": `Remove folder filter: ${label}`,
        text: `Folder: ${label}`,
      });
      chip.addEventListener("click", () => {
        state = withDirFilter(state, null);
        renderBody();
      });
      filterStrip.append(chip);
    }
    const clearBtn = el(doc, "button", {
      type: "button",
      class: "chip-clear",
      text: "Clear",
    });
    clearBtn.addEventListener("click", () => {
      state = withControl(state, { filterLanguage: null, filterDir: null });
      renderBody();
    });
    filterStrip.append(clearBtn);
  }

  function renderKpis() {
    kpiRegion.textContent = "";
    if (!report) {
      return;
    }
    for (const card of buildKpiCards(report, graph, state)) {
      const detailNode = el(doc, "div", { class: "ca-kpi-detail" });
      if (card.warningText && card.detail.includes(card.warningText)) {
        const idx = card.detail.indexOf(card.warningText);
        const before = card.detail.slice(0, idx);
        const after = card.detail.slice(idx + card.warningText.length);
        if (before) {
          detailNode.append(before);
        }
        detailNode.append(el(doc, "span", { class: "ca-kpi-warning", text: card.warningText }));
        if (after) {
          detailNode.append(after);
        }
      } else {
        detailNode.textContent = card.detail;
      }
      kpiRegion.append(
        el(
          doc,
          "div",
          {
            class: "ca-kpi-card",
            "data-kpi": card.id,
          },
          el(doc, "div", { class: "ca-kpi-label", text: card.label }),
          el(doc, "div", { class: "ca-kpi-value", text: card.value }),
          detailNode,
        ),
      );
    }
  }

  function renderTables() {
    tablesRegion.textContent = "";
    if (!report) {
      return;
    }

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
      const table = el(doc, "table", { class: "data-grid ca-table" });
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
        const toggleLang = () => {
          state = withLanguageFilter(state, row.language);
          renderBody();
        };
        const langBtn = el(
          doc,
          "button",
          {
            type: "button",
            class: active ? "ca-lang-btn is-selected" : "ca-lang-btn",
            "data-selected": active ? "true" : undefined,
          },
          swatchLabel(row.language, row.language),
        );
        langBtn.addEventListener("click", toggleLang);
        const shareBar = el(doc, "span", { class: "ca-inline-bar", "aria-hidden": "true" });
        const fill = el(doc, "span", { class: "ca-inline-bar-fill" });
        fill.style.width = `${Math.max(0, Math.min(100, row.share * 100)).toFixed(1)}%`;
        applyDistributionColor(fill, mb, row.language);
        shareBar.append(fill);

        const langCell = el(doc, "td", {}, langBtn);
        const tr = el(
          doc,
          "tr",
          { class: active ? "is-selected" : undefined },
          langCell,
          el(doc, "td", { class: "data-num", text: formatCount(row.sourceFiles) }),
          el(doc, "td", { class: "data-num ca-strong", text: formatCount(row.codeLines) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.commentLines) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.blankLines) }),
          el(
            doc,
            "td",
            { class: "data-num ca-share-cell" },
            shareBar,
            el(doc, "span", { text: formatPercent(row.share) }),
          ),
        );
        decorateInteractiveRow(tr, langCell, {
          detail: buildLanguageDetail(report, graph, row, active),
          onClick: toggleLang,
        });
        tbody.append(tr);
      }
      tbody.append(
        el(
          doc,
          "tr",
          { class: "ca-total-row" },
          el(doc, "td", { text: "Total" }),
          el(doc, "td", { class: "data-num", text: formatCount(codeModel.total.sourceFiles) }),
          el(doc, "td", { class: "data-num", text: formatCount(codeModel.total.codeLines) }),
          el(doc, "td", { class: "data-num", text: formatCount(codeModel.total.commentLines) }),
          el(doc, "td", { class: "data-num", text: formatCount(codeModel.total.blankLines) }),
          el(doc, "td", { class: "data-num", text: "100.0%" }),
        ),
      );
      table.append(tbody);
      codeSection.append(wrapTable(table));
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
      const table = el(doc, "table", { class: "data-grid ca-table" });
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
        const formatCell = el(doc, "td", {}, swatchLabel(row.id, row.id));
        const tr = el(
          doc,
          "tr",
          {},
          formatCell,
          el(doc, "td", { class: "data-num", text: formatCount(row.files) }),
          el(doc, "td", { class: "data-num ca-strong", text: formatCount(row.words) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.paragraphs) }),
          el(doc, "td", { class: "data-num", text: row.pages.toFixed(1) }),
          el(doc, "td", { class: "data-num", text: formatBytes(row.size) }),
        );
        decorateInteractiveRow(tr, formatCell, {
          detail: buildDocumentDetail(row),
        });
        tbody.append(tr);
      }
      table.append(tbody);
      docsSection.append(wrapTable(table));
    }
    tablesRegion.append(docsSection);

    // 3. Directory Tree & Type-Mix (`tree` view)
    const treeRows = buildTreeRows(report);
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
      const table = el(doc, "table", { class: "data-grid ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            el(doc, "th", { scope: "col", text: "Folder" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Files" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Size" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Code" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Age" }),
            el(doc, "th", { scope: "col", text: "Type Mix" }),
          ),
        ),
      );
      const tbody = el(doc, "tbody");
      for (const row of treeRows) {
        const nameCell = el(doc, "td");
        nameCell.style.paddingInlineStart = `${row.depth * 16 + 10}px`;
        if (row.path) {
          nameCell.append(pathLink(row.servedPath, row.kind === "dir" ? `${row.name}/` : row.name));
        } else {
          nameCell.append(el(doc, "span", { class: "ca-strong", text: "." }));
        }

        const mixBar = el(doc, "div", { class: "ca-mix-bar" });
        for (const seg of row.typeMix) {
          const part = el(doc, "span", {
            class: "ca-mix-seg",
            "data-tip-text": `${seg.fileType}: ${formatCount(seg.files)} files (${formatPercent(seg.share)})`,
          });
          part.style.width = `${Math.max(2, seg.share * 100).toFixed(1)}%`;
          applyDistributionColor(part, mb, seg.fileType);
          mixBar.append(part);
        }

        const tr = el(
          doc,
          "tr",
          {},
          nameCell,
          el(doc, "td", { class: "data-num", text: formatCount(row.files) }),
          el(doc, "td", { class: "data-num", text: formatBytes(row.size) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.codeLines) }),
          ageCell(row.timeAt, row.ageSeconds),
          el(doc, "td", {}, mixBar),
        );
        decorateInteractiveRow(tr, nameCell, {
          detail: buildTreeRowDetail(row),
          onClick: row.path ? () => openServedPath(row.servedPath) : null,
        });
        tbody.append(tr);
      }
      table.append(tbody);
      treeSection.append(wrapTable(table));
    }
    tablesRegion.append(treeSection);

    // 4. Classification Switcher (`languages` | `families` | `types` | `extensions`)
    const clsRows = buildClassificationRows(report, state);
    const clsHeader = el(
      doc,
      "div",
      { class: "section-heading-row ca-section-head" },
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
      const table = el(doc, "table", { class: "data-grid ca-table" });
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
        const active = row.filterableLanguage && state.filterLanguage === row.id;
        const catCell = el(doc, "td", {}, swatchLabel(row.id, row.label));
        const tr = el(
          doc,
          "tr",
          { class: active ? "is-selected" : undefined },
          catCell,
          el(doc, "td", { class: "data-num", text: formatCount(row.files) }),
          el(doc, "td", { class: "data-num", text: formatBytes(row.size) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.codeLines) }),
          el(doc, "td", { class: "data-num", text: formatPercent(row.share) }),
        );
        decorateInteractiveRow(tr, catCell, {
          detail: buildClassificationDetail(row, active),
          onClick: row.filterableLanguage
            ? () => {
                state = withLanguageFilter(state, row.id);
                renderBody();
              }
            : null,
        });
        tbody.append(tr);
      }
      table.append(tbody);
      clsSection.append(wrapTable(table));
    }
    tablesRegion.append(clsSection);

    // 5. Largest & Recent Files (`largest` | `recent`)
    const rankedModel = buildRankedFileRows(report, state);
    const filesHeader = el(
      doc,
      "div",
      { class: "section-heading-row ca-section-head" },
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
      const table = el(doc, "table", { class: "data-grid ca-table" });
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
        const pathCell = el(doc, "td", {}, pathLink(row.servedPath, row.path));
        const tr = el(
          doc,
          "tr",
          {},
          pathCell,
          el(doc, "td", {}, swatchLabel(row.fileType, row.fileType)),
          el(doc, "td", { class: "data-num", text: formatBytes(row.size) }),
          el(doc, "td", { class: "data-num", text: formatCount(row.codeLines) }),
          ageCell(row.timeAt, row.ageSeconds),
        );
        decorateInteractiveRow(tr, pathCell, {
          detail: buildFileRowDetail(row, graph),
          onClick: () => openServedPath(row.servedPath),
        });
        tbody.append(tr);
      }
      table.append(tbody);
      filesSection.append(wrapTable(table));
    }
    tablesRegion.append(filesSection);

    // 6. Age Distribution (`ages` view)
    const ageRows = buildAgeBandRows(report);
    const agesSection = el(
      doc,
      "section",
      { class: "ca-section", "data-section": "ages" },
      el(doc, "h2", { class: "section-heading", text: "Age Distribution" }),
    );
    if (!ageRows.length) {
      agesSection.append(el(doc, "p", { class: "ca-empty", text: "No file age bands reported." }));
    } else {
      const table = el(doc, "table", { class: "data-grid ca-table" });
      table.append(
        el(
          doc,
          "thead",
          {},
          el(
            doc,
            "tr",
            {},
            el(doc, "th", { scope: "col", text: "Band" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Files" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Size" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Share" }),
            el(doc, "th", { scope: "col", class: "data-num", text: "Cumulative" }),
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
            el(doc, "td", { class: "data-num", text: formatCount(row.files) }),
            el(doc, "td", { class: "data-num", text: formatBytes(row.size) }),
            el(doc, "td", { class: "data-num", text: formatPercent(row.share) }),
            el(doc, "td", { class: "data-num", text: formatPercent(row.cumulativeShare) }),
          ),
        );
      }
      table.append(tbody);
      agesSection.append(wrapTable(table));
    }
    tablesRegion.append(agesSection);

    // 7. Coverage & Diagnostics collapsible section (shared .section-heading +
    //    .section-disclosure-trigger, matching Overview and Pulse disclosures).
    const diag = buildDiagnosticsModel(report, graph);
    const diagSection = el(doc, "section", {
      class: state.diagnosticsOpen
        ? "ca-section ca-diagnostics"
        : "ca-section ca-diagnostics ca-diagnostics-collapsed",
    });
    const diagToggle = el(doc, "button", {
      type: "button",
      class: "section-disclosure-trigger disclosure-toggle",
      "aria-expanded": state.diagnosticsOpen ? "true" : "false",
      "aria-controls": diagBodyId,
      text: "Coverage & Diagnostics",
    });
    const diagMeta = el(doc, "span", {
      class: "ca-diagnostics-meta",
      text: `${diag.complete ? "complete" : "partial"} · ${formatCount(diag.ignoreFilesApplied)} .gitignore ${diag.ignoreFilesApplied === 1 ? "file" : "files"}`,
    });
    const diagHeading = el(
      doc,
      "h2",
      { class: "section-heading ca-diagnostics-heading" },
      diagToggle,
      diagMeta,
    );
    const diagBody = el(doc, "div", {
      id: diagBodyId,
      class: "ca-diagnostics-body",
      hidden: !state.diagnosticsOpen,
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
    diagBody.append(dl);
    diagToggle.addEventListener("click", () => {
      const nextOpen = !state.diagnosticsOpen;
      state = withControl(state, { diagnosticsOpen: nextOpen });
      diagToggle.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      diagBody.hidden = !nextOpen;
      diagSection.classList.toggle("ca-diagnostics-collapsed", !nextOpen);
    });
    diagSection.append(diagHeading, diagBody);
    tablesRegion.append(diagSection);
  }

  function renderStatus() {
    statusRegion.textContent = "";
    if (loading && !report) {
      if (typeof mb?.createLoadingProgress === "function") {
        statusRegion.append(mb.createLoadingProgress("missing", "Loading code analysis", doc));
      }
      return;
    }
    if (loadError) {
      const copyWrap = el(
        doc,
        "div",
        { class: "ca-notice-copy" },
        el(doc, "p", { text: loadError }),
      );
      if (loadRemedy) {
        const remedyText = loadRemedy.command
          ? `${loadRemedy.text} Run: ${loadRemedy.command}`
          : loadRemedy.text;
        copyWrap.append(el(doc, "p", { class: "ca-remedy", text: remedyText }));
      }
      const retryBtn = el(doc, "button", {
        type: "button",
        class: "btn",
        text: "Retry",
      });
      retryBtn.addEventListener("click", () => {
        void fetchData({ fresh: true });
      });
      const notice = el(
        doc,
        "div",
        { class: "notice ca-notice", "data-severity": "error", role: "alert" },
        copyWrap,
        retryBtn,
      );
      statusRegion.append(notice);
    }
  }

  function renderBody() {
    renderControls();
    renderStatus();
    renderKpis();
    renderFilterStrip();
    vizHandle?.update({ report, graph, state });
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
    renderControls();
    renderStatus();

    const includeFiles = Boolean(options.vizBridge);
    const shouldFetchGraph = options.loadGraph !== false;

    try {
      const reportPromise = mb.fetchPluginData(
        "code-analysis",
        "report",
        reportParams(currentPath, state, { includeFiles, fresh: opts.fresh }),
        { signal: controller.signal },
      );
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
      report = /** @type {Record<string, any>} */ (nextReport);
      graph = /** @type {Record<string, any> | null} */ (nextGraph);
      loading = false;
      renderBody();
    } catch (err) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      loading = false;
      loadError = errorMessage(err);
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
        }
      } catch (_ignored) {
        // Keep primary error message when status cannot be reached.
      }
      if (!disposed && seq === requestSeq) {
        renderBody();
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
