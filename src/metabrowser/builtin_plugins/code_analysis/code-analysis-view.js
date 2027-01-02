// Code Analysis folder tab controller.
//
// First-paint architecture:
//   1. /report and /graph launch first (at most 2 concurrent streams, preserving HTTP/1.1
//      slots for Overview, Files, Diff, and /api/health); /report paints immediately
//      (summary, Code by Language, Where the Code Lives, Diagnostics).
//   2. /history launches as soon as /report settles, hydrating Code River and churn while
//      keeping <= 2 concurrent requests open at every instant.
//   3. All three empty-state slots upgrade in place from Tier 1 to Tier 2 measured tallies
//      via mb.createTallyProgress and abort immediately on suspend() so inactive views
//      never hold sockets open.
//   4. The Show ignored checkbox stays mounted across every scope change so focus is kept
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
  supportedGraphLanguages,
  withControl,
} from "./code-analysis-model.js";
import { extractCodeCycleSccs, renderCycleInspector } from "./cycle-inspector.js";
import { escHtml } from "./viz-canvas.js";

/** @type {Promise<void> | null} */
let stylesLoading = null;
/** Coalesce filesystem notifications calmly so heavy CLI scans never stampede. */
const INVENTORY_REFRESH_DEBOUNCE_MS = 5000;
/** Ephemeral/VCS directories whose churn never changes excluded source metrics. */
const IGNORED_NOISE_SEGMENTS = new Set([
  ".git",
  "__pycache__",
  ".pytest_cache",
  ".mypy_cache",
  ".ruff_cache",
  ".venv",
  "node_modules",
]);
/** Percentage widths encode the measured share, independent of the current theme. */
const PERCENT_SCALE = 100;
let diagnosticsIdSeq = 0;

/**
 * Mirror static/inventory-scope.js path intersection so inventory events outside the
 * currently browsed folder never trigger unnecessary Code Analysis reloads.
 * @param {unknown} changedPaths
 * @param {string} scopePath
 * @param {boolean} excludeIgnoredNoise
 */
function pathsIntersectScope(changedPaths, scopePath, excludeIgnoredNoise = false) {
  if (!Array.isArray(changedPaths)) {
    return true;
  }
  return changedPaths.some((changed) => {
    if (typeof changed !== "string") {
      return false;
    }
    if (excludeIgnoredNoise && changed !== "") {
      const segs = changed.split("/");
      if (segs.some((seg) => IGNORED_NOISE_SEGMENTS.has(seg))) {
        return false;
      }
    }
    return (
      changed === scopePath ||
      changed === "" ||
      scopePath === "" ||
      changed.startsWith(`${scopePath}/`) ||
      scopePath.startsWith(`${changed}/`)
    );
  });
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
 *   mountRiverPanel?: ((host: HTMLElement, api: any) => { update: (data: any) => void, setProgress?: (snapshot: MetabrowserProgressSnapshot | null) => void, suspend?: () => void, resume?: () => void, dispose: () => void }) | null,
 *   mountContoursPanel?: ((host: HTMLElement, api: any) => { update: (data: any) => void, setProgress?: (snapshot: MetabrowserProgressSnapshot | null) => void, suspend?: () => void, resume?: () => void, dispose: () => void }) | null,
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
  /** @type {string | null} */
  let historyError = null;
  let graphPending = false;
  let historyPending = false;
  let reportPending = false;
  /** @type {MetabrowserProgressSnapshot | null} */
  let reportProgress = null;
  /** @type {MetabrowserProgressSnapshot | null} */
  let graphProgress = null;
  /** @type {MetabrowserProgressSnapshot | null} */
  let historyProgress = null;
  /** @type {MetabrowserTallyProgressHandle | null} */
  let reportTally = null;
  /** @type {MetabrowserTallyProgressHandle | null} */
  let hotspotsTally = null;
  let hasCompletedInitialLoad = false;
  let pendingInventoryRefresh = false;
  let cycleMenuOpen = false;
  /** @type {ReadonlyArray<string> | null} */
  let activeCyclePaths = null;
  /** @type {Record<string, unknown> | null} */
  let cachedCycleGraph = null;
  /** @type {ReturnType<typeof extractCodeCycleSccs>} */
  let cachedCycleSccs = [];
  /** @type {Map<string, string>} */
  let cachedServedPathByRel = new Map();
  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let needsHydration = false;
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
  let renderedSupportedLanguagesKey = "";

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
      void fetchData({ fresh: false, resetScope: true, refreshHistory: false });
    },
  });

  /**
   * Request a Code Analysis data hook with opt-in NDJSON streaming when supported,
   * falling back cleanly to `fetchPluginData` in minimal test stubs.
   *
   * @param {string} route
   * @param {Record<string, unknown>} params
   * @param {MetabrowserPluginDataStreamOptions} [streamOptions]
   */
  function fetchStream(route, params, streamOptions) {
    if (typeof mb.fetchPluginDataStream === "function") {
      return mb.fetchPluginDataStream("code-analysis", route, params, streamOptions);
    }
    return mb.fetchPluginData("code-analysis", route, params, { signal: streamOptions?.signal });
  }

  /**
   * Mount a persistent tally progress handle, falling back to `createLoadingProgress`
   * when a minimal test stub does not provide `createTallyProgress`.
   *
   * @param {HTMLElement} host
   * @param {"missing" | "busy"} kind
   * @param {string} accessibleLabel
   * @returns {MetabrowserTallyProgressHandle}
   */
  function mountTallyProgress(host, kind, accessibleLabel) {
    if (typeof mb.createTallyProgress === "function") {
      return mb.createTallyProgress(host, { kind, label: accessibleLabel, doc });
    }
    const element = mb.createLoadingProgress(
      kind === "busy" ? "updating" : "missing",
      accessibleLabel,
      doc,
    );
    host.append(element);
    return {
      element,
      update() {},
      clear() {
        element.remove();
      },
      dispose() {
        element.remove();
      },
    };
  }

  function disposeReportTally() {
    reportTally?.dispose();
    reportTally = null;
  }

  function disposeHotspotsTally() {
    hotspotsTally?.dispose();
    hotspotsTally = null;
  }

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
   * @param {string} [viewId]
   */
  function openPath(servedPath, fragment, viewId) {
    if (!mb.navigation || typeof mb.navigation.open !== "function") {
      return;
    }
    const target = fragment ? { path: servedPath, fragment } : { path: servedPath };
    if (viewId) {
      void mb.navigation.open(target, { viewId });
    } else {
      void mb.navigation.open(target);
    }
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

  function activeSupportedGraphLanguages() {
    return supportedGraphLanguages(report, graph);
  }

  /** @param {string} rawLanguage */
  function toggleLanguageFilter(rawLanguage) {
    const family = canonicalLanguageFamily(mb, rawLanguage);
    const next = state.activeLanguage === family ? null : family;
    if (next !== null && !graphDialectsForFamily(next, activeSupportedGraphLanguages())) {
      return;
    }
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
    const dialects = family
      ? graphDialectsForFamily(family, activeSupportedGraphLanguages())
      : null;
    if (family && !dialects) {
      return;
    }
    const controller = new AbortController();
    activeLangGraphAbort = controller;
    const seq = requestSeq;
    const gSeq = ++graphRequestSeq;
    try {
      const result = await fetchStream(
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

  /** @type {{ update: (data: any) => void, setProgress?: (snapshot: MetabrowserProgressSnapshot | null) => void, suspend?: () => void, resume?: () => void, dispose: () => void } | null} */
  let riverPanel =
    typeof options.mountRiverPanel === "function"
      ? options.mountRiverPanel(riverSlot, vizApi)
      : null;
  /** @type {{ update: (data: any) => void, setProgress?: (snapshot: MetabrowserProgressSnapshot | null) => void, suspend?: () => void, resume?: () => void, dispose: () => void } | null} */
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
      graphProgress,
      historyProgress,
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

    const overviewGrid = el(doc, "div", { class: "ca-overview-grid" });

    const languageSection = el(doc, "section", {
      class: "ca-section ca-language-section",
      "data-section": "code",
    });
    const languageHead = el(
      doc,
      "div",
      { class: "ca-heading-row ca-heading-row-text" },
      el(doc, "h2", { class: "section-heading", text: "Code by Language" }),
      el(doc, "span", { class: "ca-coverage", text: summary.coverageText }),
    );
    languageSection.append(languageHead);
    for (const note of summary.notes) {
      languageSection.append(el(doc, "p", { class: "ca-partial-note", text: note }));
    }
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
      const supportedLangs = activeSupportedGraphLanguages();
      renderedSupportedLanguagesKey = supportedLangs.join(",");
      for (const row of languages.rows) {
        const key = resolveDistributionKey(mb, row.language);
        const family = mb.fileTypes?.families.find((entry) => `family:${entry.id}` === key);
        const familyId = canonicalLanguageFamily(mb, row.language);
        const displayLabel = family?.label ?? row.language;
        const canCrossFilter = graphDialectsForFamily(familyId, supportedLangs) !== null;
        const isSelected = canCrossFilter && state.activeLanguage === familyId;
        const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
        applyDistributionColor(swatch, mb, row.language);

        const labelContent = el(doc, "span", { class: "ca-swatch-label" }, swatch, displayLabel);
        /** @type {HTMLElement} */
        let labelLead = labelContent;
        if (canCrossFilter) {
          const langBtn = el(
            doc,
            "button",
            {
              type: "button",
              class: "ca-lang-filter-btn",
              "data-selected": String(isSelected),
            },
            labelContent,
          );
          langBtn.addEventListener("click", (evt) => {
            evt.stopPropagation();
            toggleLanguageFilter(row.language);
          });
          labelLead = langBtn;
        }

        const label = el(doc, "th", { scope: "row", class: "ca-language-label" }, labelLead);
        if (row.coverageText) {
          label.append(el(doc, "span", { class: "ca-row-coverage", text: row.coverageText }));
        }
        const rowClass = canCrossFilter
          ? `ca-row-interactive${isSelected ? " is-selected" : ""}`
          : "ca-row-static";
        const tr = el(
          doc,
          "tr",
          {
            class: rowClass,
            "data-language": row.language,
            "data-family": familyId,
            "data-graph-filterable": String(canCrossFilter),
          },
          label,
        );
        for (const value of [row.codeLines, row.commentLines, row.blankLines]) {
          tr.append(el(doc, "td", { class: "data-num", text: formatCount(value) }));
        }
        tr.append(el(doc, "td", { class: "data-num", text: formatPercent(row.share) }));

        if (canCrossFilter) {
          tr.addEventListener("click", () => toggleLanguageFilter(row.language));
        }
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
          if (canCrossFilter) {
            lines.push(
              isSelected
                ? "Click to clear language filter"
                : "Click to filter visualizations and hotspots by this language",
            );
          } else {
            lines.push("Not included in current fdu code graph");
          }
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

      const totalShare =
        summary.codeLines !== null && summary.codeLines > 0 ? formatPercent(1) : "—";
      const totalRow = el(
        doc,
        "tr",
        { class: "ca-total-row" },
        el(doc, "th", { scope: "row", class: "ca-total-label", text: "Total" }),
        el(doc, "td", { class: "data-num", text: formatCount(summary.codeLines) }),
        el(doc, "td", { class: "data-num", text: formatCount(summary.commentLines) }),
        el(doc, "td", { class: "data-num", text: formatCount(summary.blankLines) }),
        el(doc, "td", { class: "data-num", text: totalShare }),
      );
      table.append(el(doc, "tfoot", {}, totalRow));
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
                openPath(joinServedPath(currentPath, row.path), "code", "code");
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
      cachedCycleGraph = null;
      cachedCycleSccs = [];
      cachedServedPathByRel = new Map();
      cycleHost.textContent = "";
      cycleHost.hidden = true;
      return;
    }
    if (cachedCycleGraph !== graph) {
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
      cachedCycleGraph = graph;
      cachedCycleSccs = extractCodeCycleSccs(rawFiles, rawEdges, backendCycles);
      cachedServedPathByRel = servedPathByRel;
    }
    const sccs = cachedCycleSccs;
    const servedPathByRel = cachedServedPathByRel;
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
    mb.tooltip?.hide?.(hotspotsHost);
    if (!report) {
      unbindHotspotTabs?.();
      unbindHotspotTabs = null;
      disposeHotspotsTally();
      hotspotsHost.textContent = "";
      return;
    }
    if (graphPending && !graph) {
      if (!hotspotsTally) {
        unbindHotspotTabs?.();
        unbindHotspotTabs = null;
        hotspotsHost.textContent = "";
        const loadingSec = section("Structural Hotspots", "hotspots");
        hotspotsTally = mountTallyProgress(loadingSec, "missing", "Graphing code structure");
        hotspotsHost.append(loadingSec);
      }
      if (graphProgress) {
        hotspotsTally.update(graphProgress);
      }
      return;
    }
    disposeHotspotsTally();
    unbindHotspotTabs?.();
    unbindHotspotTabs = null;
    hotspotsHost.textContent = "";
    if (graphError && !graph) {
      const errSec = section("Structural Hotspots", "hotspots");
      const retry = el(doc, "button", { class: "btn", type: "button", text: "Retry" });
      retry.addEventListener("click", () => {
        if (disposed || suspended) {
          return;
        }
        const controller = activeAbort ?? new AbortController();
        activeAbort = controller;
        void runGraphFetch({
          fresh: true,
          controller,
          seq: requestSeq,
          gSeq: ++graphRequestSeq,
        });
      });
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
    root.setAttribute("aria-busy", String(!report && !loadError && reportPending));
    if (loadError) {
      disposeReportTally();
      statusRegion.textContent = "";
      const retry = el(doc, "button", { class: "btn ca-retry-btn", type: "button", text: "Retry" });
      retry.addEventListener(
        "click",
        () => void fetchData({ fresh: true, resetScope: true, refreshHistory: true }),
      );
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
    if (!report && reportPending) {
      if (!reportTally) {
        statusRegion.replaceChildren();
        reportTally = mountTallyProgress(statusRegion, "missing", "Analyzing code metrics");
      }
      if (reportProgress) {
        reportTally.update(reportProgress);
      }
      return null;
    }
    disposeReportTally();
    statusRegion.textContent = "";
    return null;
  }

  /** @param {boolean} [keepPending] */
  function retireAll(keepPending = false) {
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
    historyError = null;
    reportPending = keepPending;
    graphPending = false;
    historyPending = false;
    reportProgress = null;
    graphProgress = null;
    historyProgress = null;
    playheadCutoffTs = null;
    cycleMenuOpen = false;
    activeCyclePaths = null;
    cachedCycleGraph = null;
    cachedCycleSccs = [];
    cachedServedPathByRel = new Map();
    disposeReportTally();
    disposeHotspotsTally();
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

  /** @param {number} seq */
  function maybeCompleteLoad(seq) {
    if (disposed || seq !== requestSeq) {
      return;
    }
    if (!reportPending && !graphPending && !historyPending) {
      hasCompletedInitialLoad = true;
      if (activeAbort && !activeAbort.signal.aborted) {
        activeAbort = null;
      }
      maybeDrainPendingInventoryRefresh();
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
        void fetchData({ fresh: true, resetScope: false, refreshHistory: false });
      }
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  }

  /**
   * @param {{ fresh: boolean, controller: AbortController, seq: number, gSeq: number }} opts
   */
  async function runGraphFetch({ fresh, controller, seq, gSeq }) {
    if (disposed || suspended) {
      return;
    }
    graphPending = true;
    graphError = null;
    graphProgress = null;
    if (report && !graph) {
      renderHotspots();
      syncVizPanels();
    }
    try {
      const result = await fetchStream("graph", graphParams(currentPath, state, { fresh }), {
        signal: controller.signal,
        onProgress(snapshot) {
          if (
            disposed ||
            seq !== requestSeq ||
            gSeq !== graphRequestSeq ||
            controller.signal.aborted ||
            graph
          ) {
            return;
          }
          graphProgress = snapshot;
          if (report) {
            hotspotsTally?.update(snapshot);
            if (typeof contoursPanel?.setProgress === "function") {
              contoursPanel.setProgress(snapshot);
            } else {
              contoursPanel?.update(buildVizPayload());
            }
          }
        },
      });
      if (disposed || seq !== requestSeq || gSeq !== graphRequestSeq || controller.signal.aborted) {
        return;
      }
      graph = /** @type {Record<string, unknown>} */ (result);
      graphPending = false;
      graphError = null;
      graphProgress = null;
      if (report) {
        if (activeSupportedGraphLanguages().join(",") !== renderedSupportedLanguagesKey) {
          renderReport();
        }
        renderScopeMeta();
        renderCyclePanel();
        renderHotspots();
        renderDiagnostics();
        syncVizPanels();
      }
    } catch (error) {
      if (disposed || seq !== requestSeq || gSeq !== graphRequestSeq || controller.signal.aborted) {
        return;
      }
      graphPending = false;
      graphProgress = null;
      if (!graph) {
        graphError = errorMessage(error);
      }
      if (report) {
        renderScopeMeta();
        renderHotspots();
        syncVizPanels();
      }
    } finally {
      maybeCompleteLoad(seq);
    }
  }

  /**
   * @param {{ fresh: boolean, controller: AbortController, seq: number }} opts
   */
  async function runHistoryFetch({ fresh, controller, seq }) {
    if (disposed || suspended) {
      return;
    }
    historyPending = true;
    historyError = null;
    historyProgress = null;
    if (report && !history) {
      syncVizPanels();
    }
    try {
      const result = await fetchStream("history", historyParams(currentPath, { fresh }), {
        signal: controller.signal,
        onProgress(snapshot) {
          if (disposed || seq !== requestSeq || controller.signal.aborted || history) {
            return;
          }
          historyProgress = snapshot;
          if (report) {
            if (typeof riverPanel?.setProgress === "function") {
              riverPanel.setProgress(snapshot);
            } else {
              riverPanel?.update(buildVizPayload());
            }
          }
        },
      });
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      history = /** @type {Record<string, unknown>} */ (result);
      historyPending = false;
      historyError = null;
      historyProgress = null;
      if (report) {
        renderDiagnostics();
        syncVizPanels();
      }
    } catch (error) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      historyPending = false;
      historyProgress = null;
      if (!history) {
        historyError = errorMessage(error);
      }
      if (report) {
        renderDiagnostics();
        syncVizPanels();
      }
    } finally {
      maybeCompleteLoad(seq);
    }
  }

  /** @param {{ fresh: boolean, resetScope?: boolean, refreshHistory?: boolean }} requestOptions */
  async function fetchData(requestOptions) {
    if (disposed) {
      return;
    }
    const resetScope = requestOptions.resetScope ?? !report;
    const refreshHistory = Boolean(requestOptions.refreshHistory);
    if (resetScope) {
      retireAll(!suspended);
    } else {
      // Smooth same-scope refresh: keep existing rendered content & canvases mounted in place
      // (docs/design-system.md, "Refreshing Content") instead of blanking the page.
      activeAbort?.abort();
      activeAbort = null;
      activeLangGraphAbort?.abort();
      activeLangGraphAbort = null;
      requestSeq += 1;
      graphRequestSeq += 1;
      loadError = null;
      graphError = null;
      historyError = null;
      reportProgress = null;
      graphProgress = null;
      historyProgress = null;
    }
    if (suspended) {
      if (requestOptions.fresh) {
        dirtyWhileSuspended = true;
      } else {
        needsHydration = true;
      }
      return;
    }
    const controller = new AbortController();
    activeAbort = controller;
    const seq = requestSeq;
    const gSeq = ++graphRequestSeq;
    const willFetchHistory = refreshHistory || !history;
    const historyFresh = refreshHistory && requestOptions.fresh;

    reportPending = true;
    graphPending = true;
    historyPending = Boolean(report && willFetchHistory);
    renderStatus();
    if (report && !graph) {
      renderHotspots();
    }
    if (report && (!graph || !history)) {
      syncVizPanels();
    }

    // Launch at most 2 concurrent long streams (/report + /graph) on the initial tick so
    // the browser's 6-connection HTTP/1.1 pool keeps slots free for Overview/Files/Diff;
    // /history launches immediately once /report settles.
    void runGraphFetch({ fresh: requestOptions.fresh, controller, seq, gSeq });

    let reportSucceeded = false;
    try {
      const result = await fetchStream(
        "report",
        reportParams(currentPath, state, { fresh: requestOptions.fresh }),
        {
          signal: controller.signal,
          onProgress(snapshot) {
            if (disposed || seq !== requestSeq || controller.signal.aborted || report) {
              return;
            }
            reportProgress = snapshot;
            reportTally?.update(snapshot);
          },
        },
      );
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      reportSucceeded = true;
      reportPending = false;
      reportProgress = null;
      report = /** @type {Record<string, unknown>} */ (result);
      if (willFetchHistory) {
        historyPending = true;
      }
      renderScopeMeta();
      renderReport();
      renderCyclePanel();
      renderHotspots();
      renderDiagnostics();
      syncVizPanels();
      renderStatus();
    } catch (error) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      reportPending = false;
      reportProgress = null;
      // Preserve existing content on passive refresh failure; only blank when nothing is rendered.
      if (!report) {
        historyPending = false;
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
    } finally {
      if (!disposed && !suspended && seq === requestSeq && !controller.signal.aborted) {
        if (willFetchHistory && (reportSucceeded || report)) {
          void runHistoryFetch({ fresh: historyFresh, controller, seq });
        } else {
          historyPending = false;
          maybeCompleteLoad(seq);
        }
      }
    }
  }

  const unsubscribeInventory = mb.onInventoryChange?.((changedPaths) => {
    if (disposed || !pathsIntersectScope(changedPaths, currentPath, state.ignored === "exclude")) {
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
      void fetchData({ fresh: true, resetScope: false, refreshHistory: false });
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  });

  const initialLoad = fetchData({ fresh: false, resetScope: true, refreshHistory: false });

  return Object.freeze({
    ready: initialLoad,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      mb.tooltip?.hide?.(root);
      // Immediately release HTTP/1.1 sockets when leaving the Code tab or folder so
      // inactive retained views never starve Overview/Files/Diff navigation.
      activeAbort?.abort();
      activeAbort = null;
      activeLangGraphAbort?.abort();
      activeLangGraphAbort = null;
      reportPending = false;
      graphPending = false;
      historyPending = false;
      reportProgress = null;
      graphProgress = null;
      historyProgress = null;
      needsHydration =
        (!report && !loadError) || (!graph && !graphError) || (!history && !historyError);
      if (pendingInventoryRefresh) {
        pendingInventoryRefresh = false;
        dirtyWhileSuspended = true;
      }
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
        dirtyWhileSuspended = true;
      }
      disposeReportTally();
      disposeHotspotsTally();
      riverPanel?.suspend?.();
      contoursPanel?.suspend?.();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      if (dirtyWhileSuspended) {
        dirtyWhileSuspended = false;
        needsHydration = false;
        void fetchData({ fresh: true, resetScope: false, refreshHistory: false });
      } else if (needsHydration) {
        needsHydration = false;
        void fetchData({ fresh: false, resetScope: false, refreshHistory: false });
      }
      riverPanel?.resume?.();
      contoursPanel?.resume?.();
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
      disposeReportTally();
      disposeHotspotsTally();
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
      await fetchData({
        fresh: !pathChanged,
        resetScope: pathChanged,
        refreshHistory: !pathChanged,
      });
      return !disposed;
    },
  });
}
