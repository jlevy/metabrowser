// Code Analysis folder tab controller.
//
// First-paint architecture:
//   1. /report paints immediately (summary, Code by Language, Where the Code Lives, Diagnostics).
//   2. /graph and /history stream in parallel without blocking first paint, hydrating the
//      DAG/Cycles status badge, Code River slot, Complexity Contours slot, Cycle Inspector,
//      and Structural Hotspots tables.
//   3. The Show ignored checkbox stays mounted across every scope change so focus is kept
//      and retireAll() prevents stale replies from ever relabeling a new scope.

import {
  buildCodeLanguageRows,
  buildDiagnosticsModel,
  buildFolderRows,
  buildHotspotsModel,
  canonicalLanguageFamily,
  createInitialState,
  formatPercent,
  graphDialectsForFamily,
  graphParams,
  historyParams,
  joinServedPath,
  normalizeFolderPath,
  reportParams,
  resolveDistributionColorEntry,
  resolveDistributionKey,
  withControl,
} from "./code-analysis-model.js";
import { extractCodeCycleSccs, renderCycleInspector } from "./cycle-inspector.js";
import { escHtml } from "./viz-canvas.js";

/** @type {Promise<void> | null} */
let stylesLoading = null;
/** Coalesce filesystem notifications calmly so heavy CLI scans never stampede. */
const INVENTORY_REFRESH_DEBOUNCE_MS = 2000;
/** Percentage widths encode the measured share, independent of the current theme. */
const PERCENT_SCALE = 100;
let diagnosticsIdSeq = 0;

/**
 * Mirror static/inventory-scope.js path intersection so inventory events outside the
 * currently browsed folder never trigger unnecessary Code Analysis reloads.
 * @param {unknown} changedPaths
 * @param {string} scopePath
 */
function pathsIntersectScope(changedPaths, scopePath) {
  if (!Array.isArray(changedPaths)) {
    return true;
  }
  return changedPaths.some(
    (changed) =>
      typeof changed === "string" &&
      (changed === scopePath ||
        changed === "" ||
        scopePath === "" ||
        changed.startsWith(`${scopePath}/`) ||
        scopePath.startsWith(`${changed}/`)),
  );
}

/**
 * Load the stylesheet only when Code is opened; content remains usable on failure.
 * @param {Document} [doc]
 * @returns {Promise<void>}
 */
export function ensureCodeAnalysisStyles(doc = document) {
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
 * @param {Document} doc
 * @param {string} tag
 * @param {Record<string, string | boolean>} [attributes]
 * @param {...(Node | string)} children
 */
function el(doc, tag, attributes = {}, ...children) {
  const node = doc.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (key === "class") {
      node.className = String(value);
    } else if (key === "text") {
      node.textContent = String(value);
    } else if (key === "hidden") {
      node.hidden = Boolean(value);
    } else {
      node.setAttribute(key, String(value));
    }
  }
  node.append(...children);
  return node;
}

/** @param {unknown} error */
function errorMessage(error) {
  const payload = /** @type {{ payload?: { detail?: unknown, error?: unknown } } | null} */ (error)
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
 * Apply the same theme-aware family color as Overview.
 * @param {HTMLElement} node
 * @param {MetabrowserPublicSdk} mb
 * @param {string} language
 */
function applyDistributionColor(node, mb, language) {
  const entry = resolveDistributionColorEntry(mb, language);
  node.classList.add(entry ? "mb-distribution-mark" : "mb-distribution-other");
  if (entry) {
    node.setAttribute("data-distribution-key", entry.key);
    node.style.setProperty("--mb-distribution-color-light", entry.light);
    node.style.setProperty("--mb-distribution-color-dark", entry.dark);
  }
}

/**
 * Render a compact 16-segment symbol-DNA strip for a hotspot row.
 * @param {Document} doc
 * @param {ReadonlyArray<number>} barcode
 */
function buildBarcodeStrip(doc, barcode) {
  const strip = el(doc, "span", { class: "ca-barcode", "aria-hidden": "true" });
  const len = barcode.length;
  if (!len) {
    return strip;
  }
  const bins = 16;
  const step = Math.max(1, Math.floor(len / bins));
  for (let i = 0; i < bins; i += 1) {
    let code = 0;
    for (let j = i * step; j < Math.min(len, (i + 1) * step); j += 1) {
      if (barcode[j] > code) {
        code = barcode[j];
      }
    }
    strip.append(el(doc, "span", { class: `ca-barcode-cell ca-barcode-k${code}` }));
  }
  return strip;
}

/**
 * Mount a retained Code Analysis surface with report-first paint, parallel graph/history
 * hydration, interactive cross-filtering, Cycle Inspector, and surface retention.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   doc?: Document,
 *   mountRiverPanel?: ((host: HTMLElement, api: any) => { update: (data: any) => void, suspend?: () => void, resume?: () => void, dispose: () => void }) | null,
 *   mountContoursPanel?: ((host: HTMLElement, api: any) => { update: (data: any) => void, suspend?: () => void, resume?: () => void, dispose: () => void }) | null,
 * }} [options]
 */
export function mountCodeAnalysisView(container, ctx, mb, options = {}) {
  const doc = options.doc ?? container.ownerDocument;
  void ensureCodeAnalysisStyles(doc);

  let currentPath = normalizeFolderPath(ctx.path);
  let state = createInitialState();
  /** @type {Record<string, unknown> | null} */
  let report = null;
  /** @type {Record<string, unknown> | null} */
  let graph = null;
  /** @type {Record<string, unknown> | null} */
  let history = null;
  /** @type {string | null} */
  let loadError = null;
  /** @type {string | null} */
  let graphError = null;
  let graphPending = false;
  let historyPending = false;
  let reportPending = false;
  let hasCompletedInitialLoad = false;
  let pendingInventoryRefresh = false;
  let cycleMenuOpen = false;
  /** @type {ReadonlyArray<string> | null} */
  let activeCyclePaths = null;
  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let requestSeq = 0;
  let graphRequestSeq = 0;
  /** @type {AbortController | null} */
  let activeAbort = null;
  /** @type {AbortController | null} */
  let activeLangGraphAbort = null;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let debounceTimer = null;
  /** @type {(() => void) | null} */
  let unbindHotspotTabs = null;
  /** @type {(() => void) | null} */
  let unbindCycleInspector = null;
  /** @type {number | null} */
  let playheadCutoffTs = null;

  const diagBodyId = `ca-diagnostics-body-${++diagnosticsIdSeq}`;

  // Top-level structural regions: controls stay mounted across every scope switch so
  // keyboard focus on Show ignored is never dropped on redraw.
  const root = el(doc, "div", { class: "ca-root" });
  const controls = el(doc, "div", { class: "ca-controls" });
  const scopeLeft = el(doc, "div", { class: "ca-controls-group" });
  const scopeRight = el(doc, "div", { class: "ca-controls-meta" });
  const statusRegion = el(doc, "div", {
    class: "ca-status-region",
    "aria-live": "polite",
    tabindex: "-1",
  });
  const content = el(doc, "div", { class: "ca-report" });
  const riverSlot = el(doc, "div", { class: "ca-viz-slot ca-river-slot", hidden: true });
  const contoursSlot = el(doc, "div", { class: "ca-viz-slot ca-contours-slot", hidden: true });
  const cycleHost = el(doc, "div", { class: "ca-cycle-host", hidden: true });
  const hotspotsHost = el(doc, "div", { class: "ca-hotspots-host" });
  const diagnosticsHost = el(doc, "div", { class: "ca-diagnostics-host" });

  controls.append(scopeLeft, scopeRight);
  container.textContent = "";
  root.append(
    controls,
    statusRegion,
    content,
    riverSlot,
    contoursSlot,
    cycleHost,
    hotspotsHost,
    diagnosticsHost,
  );
  container.append(root);

  if (mb.sourceKind?.() !== "git_revision" && mb.filterControls) {
    const checkSlot = el(doc, "span", { class: "ca-chip-slot" });
    checkSlot.innerHTML = mb.filterControls.checkHtml({
      key: "ca-include-ignored",
      label: "Show ignored",
      checked: false,
    });
    scopeLeft.append(checkSlot);
  } else {
    scopeLeft.hidden = true;
  }

  const unbindControls = mb.filterControls?.bind(controls, {
    onToggle(key, checked) {
      if (key !== "ca-include-ignored" || disposed) {
        return;
      }
      state = withControl(state, {
        ignored: checked ? "include" : "exclude",
        cycleInspectorOpen: false,
        cycleFocusPath: null,
      });
      cycleMenuOpen = false;
      activeCyclePaths = null;
      void fetchData({ fresh: false, resetScope: true });
    },
  });

  /** @param {string} title @param {string} sectionName */
  function section(title, sectionName) {
    return el(
      doc,
      "section",
      { class: "ca-section", "data-section": sectionName },
      el(doc, "h2", { class: "section-heading", text: title }),
    );
  }

  /** @param {number | null} value */
  function formatCount(value) {
    return value === null ? "—" : mb.formatInteger(value);
  }

  /**
   * Open a served path (file or folder) through Metabrowser's shared navigation API.
   * @param {string} servedPath
   * @param {string} [fragment]
   */
  function openPath(servedPath, fragment) {
    if (!mb.navigation || typeof mb.navigation.open !== "function") {
      return;
    }
    const target = fragment ? { path: servedPath, fragment } : { path: servedPath };
    void mb.navigation.open(target);
  }

  /**
   * Smoothly scroll the dedicated Code Cycles section into view, respecting reduced motion,
   * and optionally hand focus to its heading disclosure trigger.
   * @param {"start" | "nearest"} block
   * @param {boolean} [moveFocus]
   */
  function scrollCyclesIntoView(block, moveFocus = false) {
    const sectionEl =
      typeof cycleHost.querySelector === "function"
        ? cycleHost.querySelector(".ca-cycles-section")
        : null;
    if (!sectionEl) {
      return;
    }
    const reduced =
      typeof doc.defaultView?.matchMedia === "function" &&
      doc.defaultView.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (typeof sectionEl.scrollIntoView === "function") {
      try {
        sectionEl.scrollIntoView({ block, behavior: reduced ? "auto" : "smooth" });
      } catch {
        // Ignore environments without smooth scrollIntoView.
      }
    }
    sectionEl.classList.remove("ca-section-arrived");
    sectionEl.classList.add("ca-section-arrived");
    if (moveFocus) {
      const trigger = sectionEl.querySelector(".ca-cycles-trigger");
      if (trigger && typeof (/** @type {HTMLElement} */ (trigger).focus) === "function") {
        try {
          /** @type {HTMLElement} */ (trigger).focus({ preventScroll: true });
        } catch {
          // Ignore non-focusable stubs.
        }
      }
    }
  }

  /** @param {string | null} focusPath */
  function openCycleInspector(focusPath = null) {
    state = withControl(state, {
      cycleInspectorOpen: true,
      cycleFocusPath: focusPath,
      cycleShowAllEdges: false,
    });
    cycleMenuOpen = false;
    renderScopeMeta();
    renderCyclePanel();
    syncVizPanels();
    scrollCyclesIntoView("nearest", false);
  }

  /** @param {string} rawLanguage */
  function toggleLanguageFilter(rawLanguage) {
    const family = canonicalLanguageFamily(mb, rawLanguage);
    const next = state.activeLanguage === family ? null : family;
    state = withControl(state, { activeLanguage: next });
    renderScopeMeta();
    renderReport();
    renderHotspots();
    syncVizPanels();

    // When the displayed graph is truncated, fetch the language-scoped graph from the
    // backend so cross-filtering never shows a false empty subset.
    const totals = /** @type {Record<string, unknown> | null} */ (graph?.totals ?? null);
    if (totals?.files_truncated) {
      void fetchLanguageScopedGraph(next);
    }
  }

  /** @param {string | null} family */
  async function fetchLanguageScopedGraph(family) {
    activeLangGraphAbort?.abort();
    activeLangGraphAbort = null;
    if (disposed || suspended) {
      return;
    }
    const dialects = family ? graphDialectsForFamily(family) : null;
    if (family && !dialects) {
      return;
    }
    const controller = new AbortController();
    activeLangGraphAbort = controller;
    const seq = requestSeq;
    const gSeq = ++graphRequestSeq;
    try {
      const result = await mb.fetchPluginData(
        "code-analysis",
        "graph",
        graphParams(currentPath, state, { lang: dialects }),
        { signal: controller.signal },
      );
      if (disposed || seq !== requestSeq || gSeq !== graphRequestSeq || controller.signal.aborted) {
        return;
      }
      graph = /** @type {Record<string, unknown>} */ (result);
      renderScopeMeta();
      renderCyclePanel();
      renderHotspots();
      renderDiagnostics();
      syncVizPanels();
    } catch {
      // Retain existing graph state if a secondary language-scoped graph fetch fails.
    }
  }

  // Optional pluggable visualization panels (hydrated in Layers 3 & 4).
  const vizApi = Object.freeze({
    doc,
    mb,
    openFile: openPath,
    openCycleInspector,
    toggleLanguageFilter,
    setPlayheadCutoff(/** @type {number | null} */ ts) {
      playheadCutoffTs = ts;
      contoursPanel?.update(buildVizPayload());
    },
  });

  /** @type {{ update: (data: any) => void, suspend?: () => void, resume?: () => void, dispose: () => void } | null} */
  let riverPanel =
    typeof options.mountRiverPanel === "function"
      ? options.mountRiverPanel(riverSlot, vizApi)
      : null;
  /** @type {{ update: (data: any) => void, suspend?: () => void, resume?: () => void, dispose: () => void } | null} */
  let contoursPanel =
    typeof options.mountContoursPanel === "function"
      ? options.mountContoursPanel(contoursSlot, vizApi)
      : null;

  if (options.mountRiverPanel === undefined) {
    void import("./code-river-panel.js")
      .then((mod) => {
        if (disposed) {
          return;
        }
        riverPanel = mod.mountCodeRiverPanel(riverSlot, vizApi);
        if (suspended) {
          riverPanel.suspend?.();
        }
        syncVizPanels();
      })
      .catch(() => {
        // Keep the rest of Code Analysis usable if the optional river bundle fails to load.
      });
  }

  if (options.mountContoursPanel === undefined) {
    void import("./complexity-contours-panel.js")
      .then((mod) => {
        if (disposed) {
          return;
        }
        contoursPanel = mod.mountComplexityContoursPanel(contoursSlot, vizApi);
        if (suspended) {
          contoursPanel.suspend?.();
        }
        syncVizPanels();
      })
      .catch(() => {
        // Keep the rest of Code Analysis usable if the optional contours bundle fails to load.
      });
  }

  function buildVizPayload() {
    return {
      path: currentPath,
      report,
      graph,
      history,
      graphPending,
      historyPending,
      graphError,
      activeLanguage: state.activeLanguage,
      playheadCutoffTs,
      activeCyclePaths,
    };
  }

  function syncVizPanels() {
    const payload = buildVizPayload();
    if (riverPanel) {
      riverSlot.hidden = !report;
      riverPanel.update(payload);
    }
    if (contoursPanel) {
      contoursSlot.hidden = !report;
      contoursPanel.update(payload);
    }
  }

  function renderScopeMeta() {
    scopeRight.textContent = "";
    if (!report) {
      return;
    }
    if (state.activeLanguage) {
      const key = resolveDistributionKey(mb, state.activeLanguage);
      const family = mb.fileTypes?.families.find((entry) => `family:${entry.id}` === key);
      const label = family?.label ?? state.activeLanguage;
      const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
      applyDistributionColor(swatch, mb, state.activeLanguage);
      const pill = el(doc, "span", { class: "ca-active-filter" }, swatch, `Filtered: ${label}`);
      const clear = el(doc, "button", {
        type: "button",
        class: "chip chip-clear ca-filter-clear",
        text: "Clear",
      });
      clear.addEventListener("click", () => toggleLanguageFilter(state.activeLanguage ?? ""));
      scopeRight.append(pill, clear);
    }

    if (graph) {
      const totals = /** @type {Record<string, unknown> | null} */ (graph.totals ?? null);
      const cycles = typeof totals?.cycles === "number" ? totals.cycles : 0;
      const cycleFiles = typeof totals?.cycle_files === "number" ? totals.cycle_files : 0;
      if (cycles > 0) {
        const btn = el(doc, "button", {
          type: "button",
          class: "chip ca-cycle-badge ca-cycle-badge-warn",
          "aria-expanded": String(state.cycleInspectorOpen),
          "data-tip-text": "Jump to Code Cycles section",
          text: `${mb.formatInteger(cycles)} code ${cycles === 1 ? "cycle" : "cycles"} (${mb.formatInteger(cycleFiles)} files)`,
        });
        btn.addEventListener("click", () => {
          state = withControl(state, {
            cycleInspectorOpen: true,
            cycleFocusPath: null,
          });
          cycleMenuOpen = false;
          renderScopeMeta();
          renderCyclePanel();
          syncVizPanels();
          scrollCyclesIntoView("start", true);
        });
        scopeRight.append(btn);
      } else {
        scopeRight.append(
          el(doc, "span", {
            class: "ca-dag-pill",
            text: "Pure DAG · 0 code cycles",
          }),
        );
      }
    }
  }

  function renderReport() {
    mb.tooltip?.hide?.(content);
    content.textContent = "";
    if (!report) {
      return;
    }
    const languages = buildCodeLanguageRows(report, mb.formatInteger);
    const summary = languages.total;
    const summaryRegion = el(doc, "section", {
      class: "ca-summary",
      "aria-label": "Measured source lines",
    });
    const totals = el(doc, "p", { class: "ca-summary-totals" });
    /** @type {Array<[string, number | null]>} */
    const metrics = [
      ["code", summary.codeLines],
      ["comment", summary.commentLines],
      ["blank", summary.blankLines],
    ];
    for (const [label, value] of metrics) {
      totals.append(
        el(
          doc,
          "span",
          { class: "ca-summary-metric" },
          el(doc, "strong", { text: formatCount(value) }),
          ` ${label} ${value === 1 ? "line" : "lines"}`,
        ),
      );
    }
    summaryRegion.append(
      totals,
      el(doc, "p", { class: "ca-coverage", text: summary.coverageText }),
    );
    for (const note of summary.notes) {
      summaryRegion.append(el(doc, "p", { class: "ca-partial-note", text: note }));
    }
    content.append(summaryRegion);

    const overviewGrid = el(doc, "div", { class: "ca-overview-grid" });

    const languageSection = section("Code by Language", "code");
    if (languages.note) {
      languageSection.append(el(doc, "p", { class: "ca-partial-note", text: languages.note }));
    }
    if (!languages.rows.length) {
      languageSection.append(
        el(doc, "p", {
          class: "ca-empty",
          text: "No source languages reported.",
        }),
      );
    } else {
      const table = el(doc, "table", {
        class: "data-grid ca-table ca-language-table",
        "aria-label": "Code by Language, measured source lines",
      });
      const headings = el(doc, "tr");
      for (const title of ["Language", "Code", "Comments", "Blank", "Share"]) {
        headings.append(
          el(doc, "th", {
            scope: "col",
            class: title === "Language" ? "" : "data-num",
            text: title,
          }),
        );
      }
      table.append(el(doc, "thead", {}, headings));
      const body = el(doc, "tbody");
      for (const row of languages.rows) {
        const key = resolveDistributionKey(mb, row.language);
        const family = mb.fileTypes?.families.find((entry) => `family:${entry.id}` === key);
        const familyId = canonicalLanguageFamily(mb, row.language);
        const displayLabel = family?.label ?? row.language;
        const isSelected = state.activeLanguage === familyId;
        const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
        applyDistributionColor(swatch, mb, row.language);

        const langBtn = el(
          doc,
          "button",
          {
            type: "button",
            class: "ca-lang-filter-btn",
            "data-selected": String(isSelected),
          },
          el(doc, "span", { class: "ca-swatch-label" }, swatch, displayLabel),
        );
        langBtn.addEventListener("click", (evt) => {
          evt.stopPropagation();
          toggleLanguageFilter(row.language);
        });

        const label = el(doc, "th", { scope: "row", class: "ca-language-label" }, langBtn);
        if (row.coverageText) {
          label.append(el(doc, "span", { class: "ca-row-coverage", text: row.coverageText }));
        }
        const tr = el(
          doc,
          "tr",
          {
            class: `ca-row-interactive${isSelected ? " is-selected" : ""}`,
            "data-language": row.language,
            "data-family": familyId,
          },
          label,
        );
        for (const value of [row.codeLines, row.commentLines, row.blankLines]) {
          tr.append(el(doc, "td", { class: "data-num", text: formatCount(value) }));
        }
        tr.append(el(doc, "td", { class: "data-num", text: formatPercent(row.share) }));

        tr.addEventListener("click", () => toggleLanguageFilter(row.language));
        tr.addEventListener("pointerenter", () => {
          if (!mb.tooltip) {
            return;
          }
          const lines = [];
          if (row.sourceFiles !== null && row.analyzedFiles !== null) {
            lines.push(
              `${mb.formatInteger(row.analyzedFiles)} of ${mb.formatInteger(row.sourceFiles)} source ${row.sourceFiles === 1 ? "file" : "files"} measured`,
            );
          }
          if (row.commentRatio !== null) {
            lines.push(`Comment density: ${formatPercent(row.commentRatio)}`);
          }
          lines.push(
            isSelected
              ? "Click to clear language filter"
              : "Click to filter visualizations and hotspots by this language",
          );
          const html =
            `<div class="tip-name">${escHtml(displayLabel)}</div>` +
            lines.map((line) => `<div class="tip-detail">${escHtml(line)}</div>`).join("");
          mb.tooltip.show(html, tr);
        });
        tr.addEventListener("pointerleave", () => {
          mb.tooltip?.hide?.(content);
        });
        body.append(tr);
      }
      table.append(body);
      languageSection.append(el(doc, "div", { class: "ca-table-wrap" }, table));
    }
    overviewGrid.append(languageSection);

    const folders = buildFolderRows(report);
    if (folders.rows.some((row) => !row.isOther)) {
      const folderSection = section("Where the Code Lives", "folders");
      if (folders.rows.some((row) => row.isOther)) {
        folderSection.append(
          el(doc, "p", {
            class: "ca-section-note",
            text: "Other paths combines files at this level with folders outside this list.",
          }),
        );
      }
      const list = el(doc, "ol", {
        class: "ca-folder-list",
        "aria-label": "Folders by measured code lines",
      });
      for (const row of folders.rows) {
        const fill = el(doc, "span", { class: "ca-folder-bar-fill" });
        fill.style.width = `${row.share * PERCENT_SCALE}%`;
        const nameNode = row.isOther
          ? el(doc, "span", { class: "ca-folder-name", text: row.name })
          : (() => {
              const btn = el(doc, "button", {
                type: "button",
                class: "ca-folder-name ca-folder-link",
                text: row.name,
              });
              btn.addEventListener("click", () => {
                openPath(joinServedPath(currentPath, row.path));
              });
              return btn;
            })();
        list.append(
          el(
            doc,
            "li",
            { class: `ca-folder-row${row.isOther ? " ca-folder-other" : ""}` },
            nameNode,
            el(doc, "span", { class: "ca-folder-bar", "aria-hidden": "true" }, fill),
            el(doc, "strong", {
              class: "ca-folder-code data-num",
              text: formatCount(row.codeLines),
            }),
            el(doc, "span", { class: "ca-folder-share data-num", text: formatPercent(row.share) }),
          ),
        );
      }
      folderSection.append(list);
      overviewGrid.append(folderSection);
    }
    content.append(overviewGrid);
  }

  function renderCyclePanel() {
    unbindCycleInspector?.();
    unbindCycleInspector = null;
    if (!report || !graph) {
      activeCyclePaths = null;
      cycleHost.textContent = "";
      cycleHost.hidden = true;
      return;
    }
    const rawFiles = Array.isArray(graph.files) ? graph.files : [];
    const rawEdges = Array.isArray(graph.edges) ? graph.edges : [];
    const backendCycles = Array.isArray(graph.cycles) ? graph.cycles : null;
    /** @type {Map<string, string>} */
    const servedPathByRel = new Map();
    for (const item of rawFiles) {
      if (item && typeof item === "object" && typeof item.path === "string") {
        servedPathByRel.set(
          item.path,
          typeof item.served_path === "string" ? item.served_path : item.path,
        );
      }
    }
    const sccs = extractCodeCycleSccs(rawFiles, rawEdges, backendCycles);
    if (!sccs.length) {
      activeCyclePaths = null;
      cycleHost.textContent = "";
      cycleHost.hidden = true;
      return;
    }
    const resolvedIdx = state.cycleFocusPath
      ? Math.max(
          0,
          sccs.findIndex((s) => s.members.includes(state.cycleFocusPath ?? "")),
        )
      : Math.max(0, Math.min(sccs.length - 1, state.cycleSccIndex));
    activeCyclePaths = state.cycleInspectorOpen ? (sccs[resolvedIdx]?.members ?? null) : null;

    unbindCycleInspector = renderCycleInspector(doc, cycleHost, mb, {
      sccs,
      servedPathByRel,
      open: state.cycleInspectorOpen,
      menuOpen: cycleMenuOpen,
      sccIndex: state.cycleSccIndex,
      focusPath: state.cycleFocusPath,
      showAllEdges: state.cycleShowAllEdges,
      onToggleOpen(open) {
        state = withControl(state, {
          cycleInspectorOpen: open,
          cycleFocusPath: open ? state.cycleFocusPath : null,
        });
        cycleMenuOpen = false;
        renderScopeMeta();
        renderCyclePanel();
        syncVizPanels();
      },
      onMenuToggle(open) {
        cycleMenuOpen = open;
        renderCyclePanel();
      },
      onSelectScc(index) {
        state = withControl(state, {
          cycleSccIndex: index,
          cycleFocusPath: null,
          cycleShowAllEdges: false,
        });
        cycleMenuOpen = false;
        renderCyclePanel();
        syncVizPanels();
      },
      onFocusFile(path) {
        state = withControl(state, { cycleFocusPath: path, cycleShowAllEdges: false });
        renderCyclePanel();
      },
      onShowAllEdges() {
        state = withControl(state, { cycleShowAllEdges: true });
        renderCyclePanel();
      },
      onOpenFile(servedPath) {
        openPath(servedPath);
      },
      onClose() {
        state = withControl(state, { cycleInspectorOpen: false, cycleFocusPath: null });
        cycleMenuOpen = false;
        renderScopeMeta();
        renderCyclePanel();
        syncVizPanels();
      },
    });
  }

  function renderHotspots() {
    unbindHotspotTabs?.();
    unbindHotspotTabs = null;
    mb.tooltip?.hide?.(hotspotsHost);
    hotspotsHost.textContent = "";
    if (!report) {
      return;
    }
    if (graphPending && !graph) {
      const loadingSec = section("Structural Hotspots", "hotspots");
      loadingSec.append(mb.createLoadingProgress("missing", "Loading structural hotspots", doc));
      hotspotsHost.append(loadingSec);
      return;
    }
    if (graphError && !graph) {
      const errSec = section("Structural Hotspots", "hotspots");
      const retry = el(doc, "button", { class: "btn", type: "button", text: "Retry" });
      retry.addEventListener("click", () => void fetchSecondaryData({ fresh: true }));
      errSec.append(
        el(
          doc,
          "div",
          { class: "notice ca-notice", "data-severity": "warning" },
          el(doc, "p", { text: graphError }),
          retry,
        ),
      );
      hotspotsHost.append(errSec);
      return;
    }
    if (!graph) {
      return;
    }

    const hotspots = buildHotspotsModel(graph, state.activeLanguage, mb.formatInteger);
    if (hotspots.totalFiles === 0) {
      return;
    }

    const hotspotSec = el(doc, "section", {
      class: "ca-section ca-hotspots",
      "data-section": "hotspots",
    });
    const headingRow = el(
      doc,
      "div",
      { class: "section-heading-row ca-heading-row" },
      el(doc, "h2", { class: "section-heading", text: "Structural Hotspots" }),
    );
    if (mb.filterControls) {
      const tabSlot = el(doc, "div", { class: "ca-chip-slot" });
      tabSlot.innerHTML = mb.filterControls.groupHtml({
        key: "ca-hotspot-tab",
        select: "one",
        layout: "joined",
        label: "Hotspot ranking",
        options: [
          { value: "tangle", label: "Hubs & Tangle" },
          { value: "largest", label: "Largest Files" },
          { value: "blast", label: "Blast Radius" },
          { value: "deps", label: "External Deps" },
        ],
        value: state.hotspotTab,
      });
      unbindHotspotTabs = mb.filterControls.bind(tabSlot, {
        onChange(key, value) {
          if (
            key === "ca-hotspot-tab" &&
            (value === "tangle" || value === "largest" || value === "blast" || value === "deps")
          ) {
            state = withControl(state, { hotspotTab: value });
            renderHotspots();
          }
        },
      });
      headingRow.append(tabSlot);
    }
    hotspotSec.append(headingRow);

    if (hotspots.scopeNote) {
      hotspotSec.append(el(doc, "p", { class: "ca-section-note", text: hotspots.scopeNote }));
    }

    if (state.hotspotTab === "deps") {
      if (!hotspots.depRows.length) {
        hotspotSec.append(
          el(doc, "p", { class: "ca-empty", text: "No external package imports detected." }),
        );
      } else {
        const table = el(doc, "table", {
          class: "data-grid ca-table ca-deps-table",
          "aria-label": "Top external package imports",
        });
        const hrow = el(doc, "tr");
        for (const h of ["Package", "Language", "References"]) {
          hrow.append(
            el(doc, "th", { scope: "col", class: h === "References" ? "data-num" : "", text: h }),
          );
        }
        table.append(el(doc, "thead", {}, hrow));
        const tbody = el(doc, "tbody");
        for (const dep of hotspots.depRows) {
          const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
          applyDistributionColor(swatch, mb, dep.family);
          tbody.append(
            el(
              doc,
              "tr",
              {},
              el(doc, "th", { scope: "row", class: "ca-language-label", text: dep.pkg }),
              el(
                doc,
                "td",
                {},
                el(doc, "span", { class: "ca-swatch-label" }, swatch, dep.language),
              ),
              el(doc, "td", { class: "data-num", text: mb.formatInteger(dep.references) }),
            ),
          );
        }
        table.append(tbody);
        hotspotSec.append(el(doc, "div", { class: "ca-table-wrap" }, table));
      }
    } else {
      const rows =
        state.hotspotTab === "tangle"
          ? hotspots.tangleRows
          : state.hotspotTab === "largest"
            ? hotspots.largestRows
            : hotspots.blastRows;
      if (!rows.length) {
        hotspotSec.append(
          el(doc, "p", {
            class: "ca-empty",
            text: "No matching files for this ranking.",
          }),
        );
      } else {
        const table = el(doc, "table", {
          class: "data-grid ca-table ca-hotspot-table",
          "aria-label": "Structural hotspot files",
        });
        const hrow = el(doc, "tr");
        const cols = [
          ["File", ""],
          ["Code", "data-num"],
          ["Symbols", "data-num"],
          ["In / Out", "data-num"],
          ["Blast", "data-num"],
          ["Depth", "data-num"],
          ["Structure", ""],
        ];
        for (const [label, cls] of cols) {
          hrow.append(el(doc, "th", { scope: "col", class: cls, text: label }));
        }
        table.append(el(doc, "thead", {}, hrow));
        const tbody = el(doc, "tbody");
        for (const row of rows) {
          const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
          applyDistributionColor(swatch, mb, row.family);
          const fileBtn = el(
            doc,
            "button",
            { type: "button", class: "ca-inline-file-link" },
            el(doc, "span", { class: "ca-swatch-label" }, swatch, row.path),
          );
          fileBtn.addEventListener("click", (evt) => {
            evt.stopPropagation();
            openPath(row.servedPath);
          });
          const tr = el(
            doc,
            "tr",
            { class: "ca-row-interactive", "data-file": row.path },
            el(doc, "th", { scope: "row", class: "ca-language-label" }, fileBtn),
            el(doc, "td", { class: "data-num", text: formatCount(row.codeLines) }),
            el(doc, "td", { class: "data-num", text: mb.formatInteger(row.symbolCount) }),
            el(doc, "td", {
              class: "data-num",
              text: `${mb.formatInteger(row.inDegree)} / ${mb.formatInteger(row.outDegree)}`,
            }),
            el(doc, "td", { class: "data-num", text: mb.formatInteger(row.blastRadius) }),
            el(doc, "td", { class: "data-num", text: `L${row.layer}` }),
            el(doc, "td", {}, buildBarcodeStrip(doc, row.barcode)),
          );
          tr.addEventListener("click", () => openPath(row.servedPath));
          tbody.append(tr);
        }
        table.append(tbody);
        hotspotSec.append(el(doc, "div", { class: "ca-table-wrap" }, table));
      }
    }

    hotspotsHost.append(hotspotSec);
  }

  function renderDiagnostics() {
    const preserveFocus =
      !suspended &&
      (doc.activeElement === statusRegion || diagnosticsHost.contains(doc.activeElement));
    diagnosticsHost.textContent = "";
    if (!report) {
      return;
    }
    const diagnostics = buildDiagnosticsModel(report, graph, history);
    const diagnosticSection = el(doc, "section", {
      class: `ca-section ca-diagnostics${state.diagnosticsOpen ? "" : " ca-diagnostics-collapsed"}`,
    });
    const trigger = el(doc, "button", {
      class: "section-disclosure-trigger disclosure-toggle",
      type: "button",
      "aria-expanded": String(state.diagnosticsOpen),
      "aria-controls": diagBodyId,
      text: "Diagnostics",
    });
    const body = el(doc, "div", {
      class: "ca-diagnostics-body",
      id: diagBodyId,
      hidden: !state.diagnosticsOpen,
    });
    const list = el(doc, "dl", { class: "ca-diag-list" });
    /** @param {string} term @param {string} description */
    const add = (term, description) => {
      list.append(el(doc, "dt", { text: term }), el(doc, "dd", { text: description }));
    };
    add("Generator", diagnostics.generator);
    add("Freshness", `${diagnostics.source} (${diagnostics.freshness})`);
    add("Ignored files", state.ignored === "include" ? "Included" : "Excluded");
    add(
      "Ignore rules",
      `${formatCount(diagnostics.ignoreFilesApplied)} files · ${formatCount(diagnostics.ignoreRulesCount)} rules · ${formatCount(diagnostics.ignoreRulesRefused)} refused`,
    );
    if (diagnostics.analyzers.length) {
      add("Analyzers", diagnostics.analyzers.join(", "));
    }
    if (diagnostics.graphSummary) {
      add("Import graph", diagnostics.graphSummary);
    }
    if (diagnostics.historySummary) {
      add("Git history", diagnostics.historySummary);
    }
    body.append(list);
    trigger.addEventListener("click", () => {
      state = withControl(state, { diagnosticsOpen: !state.diagnosticsOpen });
      trigger.setAttribute("aria-expanded", String(state.diagnosticsOpen));
      body.hidden = !state.diagnosticsOpen;
      diagnosticSection.classList.toggle("ca-diagnostics-collapsed", !state.diagnosticsOpen);
    });
    diagnosticSection.append(el(doc, "h2", { class: "section-heading" }, trigger), body);
    diagnosticsHost.append(diagnosticSection);
    if (preserveFocus) {
      trigger.focus({ preventScroll: true });
    }
  }

  function renderStatus() {
    statusRegion.textContent = "";
    root.setAttribute("aria-busy", String(!report && !loadError));
    if (loadError) {
      const retry = el(doc, "button", { class: "btn ca-retry-btn", type: "button", text: "Retry" });
      retry.addEventListener("click", () => void fetchData({ fresh: true, resetScope: true }));
      const copy = el(doc, "div", { class: "ca-notice-copy" }, el(doc, "p", { text: loadError }));
      statusRegion.append(
        el(
          doc,
          "div",
          { class: "notice ca-notice", "data-severity": "error", role: "alert" },
          copy,
          retry,
        ),
      );
      if (!suspended && doc.activeElement === statusRegion) {
        retry.focus({ preventScroll: true });
      }
      return copy;
    }
    if (!report) {
      statusRegion.append(mb.createLoadingProgress("missing", "Loading code analysis", doc));
    }
    return null;
  }

  function retireAll() {
    // Keep focus inside Code while Diagnostics or Retry is absent. Hand it back
    // only if the user has not moved elsewhere during the request.
    const hadFocus =
      content.contains(doc.activeElement) ||
      cycleHost.contains(doc.activeElement) ||
      diagnosticsHost.contains(doc.activeElement) ||
      hotspotsHost.contains(doc.activeElement) ||
      statusRegion.contains(doc.activeElement);
    activeAbort?.abort();
    activeAbort = null;
    activeLangGraphAbort?.abort();
    activeLangGraphAbort = null;
    requestSeq += 1;
    graphRequestSeq += 1;
    report = null;
    graph = null;
    history = null;
    loadError = null;
    graphError = null;
    reportPending = false;
    graphPending = false;
    historyPending = false;
    playheadCutoffTs = null;
    cycleMenuOpen = false;
    activeCyclePaths = null;
    renderScopeMeta();
    renderReport();
    renderCyclePanel();
    renderHotspots();
    renderDiagnostics();
    syncVizPanels();
    renderStatus();
    if (hadFocus && !suspended) {
      statusRegion.focus({ preventScroll: true });
    }
  }

  function maybeDrainPendingInventoryRefresh() {
    if (disposed || suspended || !pendingInventoryRefresh) {
      return;
    }
    if (reportPending || graphPending || historyPending) {
      return;
    }
    pendingInventoryRefresh = false;
    if (debounceTimer !== null) {
      clearTimeout(debounceTimer);
    }
    debounceTimer = setTimeout(() => {
      debounceTimer = null;
      if (!disposed && !suspended) {
        void fetchData({ fresh: true, resetScope: false });
      }
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  }

  /**
   * @param {{ fresh: boolean }} requestOptions
   * @param {AbortController} [sharedController]
   * @param {number} [sharedSeq]
   */
  async function fetchSecondaryData(requestOptions, sharedController, sharedSeq) {
    if (disposed || suspended) {
      return;
    }
    const seq = sharedSeq ?? requestSeq;
    const gSeq = ++graphRequestSeq;
    const controller = sharedController ?? activeAbort ?? new AbortController();
    graphPending = true;
    historyPending = true;
    graphError = null;
    if (report) {
      renderHotspots();
      syncVizPanels();
    }

    const graphPromise = mb
      .fetchPluginData(
        "code-analysis",
        "graph",
        graphParams(currentPath, state, { fresh: requestOptions.fresh }),
        { signal: controller.signal },
      )
      .then((result) => {
        if (
          disposed ||
          seq !== requestSeq ||
          gSeq !== graphRequestSeq ||
          controller.signal.aborted
        ) {
          return;
        }
        graph = /** @type {Record<string, unknown>} */ (result);
        graphPending = false;
        graphError = null;
        if (report) {
          renderScopeMeta();
          renderCyclePanel();
          renderHotspots();
          renderDiagnostics();
          syncVizPanels();
        }
      })
      .catch((error) => {
        if (
          disposed ||
          seq !== requestSeq ||
          gSeq !== graphRequestSeq ||
          controller.signal.aborted
        ) {
          return;
        }
        graphPending = false;
        if (!graph) {
          graphError = errorMessage(error);
        }
        if (report) {
          renderScopeMeta();
          renderHotspots();
          syncVizPanels();
        }
      });

    const historyPromise = mb
      .fetchPluginData(
        "code-analysis",
        "history",
        historyParams(currentPath, { fresh: requestOptions.fresh }),
        { signal: controller.signal },
      )
      .then((result) => {
        if (disposed || seq !== requestSeq || controller.signal.aborted) {
          return;
        }
        history = /** @type {Record<string, unknown>} */ (result);
        historyPending = false;
        if (report) {
          renderDiagnostics();
          syncVizPanels();
        }
      })
      .catch(() => {
        if (disposed || seq !== requestSeq || controller.signal.aborted) {
          return;
        }
        historyPending = false;
        if (report) {
          renderDiagnostics();
          syncVizPanels();
        }
      });

    await Promise.allSettled([graphPromise, historyPromise]);
    if (!disposed && seq === requestSeq) {
      hasCompletedInitialLoad = true;
      maybeDrainPendingInventoryRefresh();
    }
  }

  /** @param {{ fresh: boolean, resetScope?: boolean }} requestOptions */
  async function fetchData(requestOptions) {
    if (disposed) {
      return;
    }
    const resetScope = requestOptions.resetScope ?? !report;
    if (resetScope) {
      retireAll();
    } else {
      // Smooth same-scope refresh: keep existing rendered content & canvases mounted in place
      // (docs/design-system.md, "Refreshing Content") instead of blanking the page.
      activeAbort?.abort();
      activeAbort = null;
      activeLangGraphAbort?.abort();
      activeLangGraphAbort = null;
      requestSeq += 1;
      loadError = null;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const controller = new AbortController();
    activeAbort = controller;
    const seq = requestSeq;
    reportPending = true;

    // Launch /graph and /history in parallel with /report on the same tick so cold load does
    // not pay sequential latency; /report still paints first as soon as it resolves.
    void fetchSecondaryData(requestOptions, controller, seq);

    try {
      const result = await mb.fetchPluginData(
        "code-analysis",
        "report",
        reportParams(currentPath, state, requestOptions),
        { signal: controller.signal },
      );
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      reportPending = false;
      report = /** @type {Record<string, unknown>} */ (result);
      renderScopeMeta();
      renderReport();
      renderCyclePanel();
      renderHotspots();
      renderDiagnostics();
      syncVizPanels();
      renderStatus();
      maybeDrainPendingInventoryRefresh();
    } catch (error) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      reportPending = false;
      // Preserve existing content on passive refresh failure; only blank when nothing is rendered.
      if (!report) {
        renderScopeMeta();
        renderReport();
        renderCyclePanel();
        renderHotspots();
        renderDiagnostics();
        syncVizPanels();
        loadError = errorMessage(error);
        const errorCopy = renderStatus();
        try {
          const status = /** @type {{ remedy?: { text?: unknown, command?: unknown } }} */ (
            await mb.fetchPluginData(
              "code-analysis",
              "status",
              { fresh: "1" },
              { signal: controller.signal },
            )
          );
          if (!disposed && seq === requestSeq && !controller.signal.aborted) {
            const remedy = status?.remedy;
            if (typeof remedy?.text === "string") {
              const text =
                typeof remedy.command === "string"
                  ? `${remedy.text} Run: ${remedy.command}`
                  : remedy.text;
              errorCopy?.append(el(doc, "p", { class: "ca-remedy", text }));
            }
          }
        } catch {
          // The original report error remains useful if the status probe also fails.
        }
      }
      maybeDrainPendingInventoryRefresh();
    }
  }

  const unsubscribeInventory = mb.onInventoryChange?.((changedPaths) => {
    if (disposed || !pathsIntersectScope(changedPaths, currentPath)) {
      return;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const busy = reportPending || graphPending || historyPending;
    if (busy) {
      // During initial load, fdu/git are already scanning the live filesystem directly;
      // ignore initial directory-crawl progress chatter instead of aborting and storming.
      if (hasCompletedInitialLoad) {
        pendingInventoryRefresh = true;
      }
      return;
    }
    if (debounceTimer !== null) {
      clearTimeout(debounceTimer);
    }
    debounceTimer = setTimeout(() => {
      debounceTimer = null;
      if (disposed || suspended) {
        return;
      }
      if (reportPending || graphPending || historyPending) {
        pendingInventoryRefresh = true;
        return;
      }
      void fetchData({ fresh: true, resetScope: false });
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  });

  const initialLoad = fetchData({ fresh: false, resetScope: true });

  return Object.freeze({
    ready: initialLoad,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      mb.tooltip?.hide?.(root);
      riverPanel?.suspend?.();
      contoursPanel?.suspend?.();
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
        dirtyWhileSuspended = true;
      }
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      riverPanel?.resume?.();
      contoursPanel?.resume?.();
      if (dirtyWhileSuspended) {
        dirtyWhileSuspended = false;
        void fetchData({ fresh: true, resetScope: false });
      }
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      mb.tooltip?.hide?.(root);
      activeAbort?.abort();
      activeAbort = null;
      activeLangGraphAbort?.abort();
      activeLangGraphAbort = null;
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      unsubscribeInventory?.();
      unbindControls?.();
      unbindHotspotTabs?.();
      unbindCycleInspector?.();
      riverPanel?.dispose();
      contoursPanel?.dispose();
    },
    /** @param {MetabrowserPublicRenderContext} next */
    async refresh(next) {
      if (disposed) {
        return false;
      }
      const nextPath = normalizeFolderPath(next.path);
      const pathChanged = nextPath !== currentPath;
      currentPath = nextPath;
      if (pathChanged) {
        state = withControl(state, {
          activeLanguage: null,
          cycleInspectorOpen: false,
          cycleFocusPath: null,
        });
        cycleMenuOpen = false;
        activeCyclePaths = null;
      }
      await fetchData({ fresh: true, resetScope: pathChanged });
      return !disposed;
    },
  });
}
