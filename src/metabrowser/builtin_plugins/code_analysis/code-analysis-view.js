// Report-only Code tab. The checkbox stays mounted while report projections are
// replaced atomically, so scope changes cannot expose stale data or discard focus.

import {
  buildCodeLanguageRows,
  buildDiagnosticsModel,
  buildFolderRows,
  createInitialState,
  formatPercent,
  normalizeFolderPath,
  reportParams,
  resolveDistributionColorEntry,
  resolveDistributionKey,
  withControl,
} from "./code-analysis-model.js";

/** @type {Promise<void> | null} */
let stylesLoading = null;
/** Coalesce inventory notifications before starting another report request. */
const INVENTORY_REFRESH_DEBOUNCE_MS = 400;
/** Percentage widths encode the measured share, independent of the current theme. */
const PERCENT_SCALE = 100;
let diagnosticsIdSeq = 0;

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
 * Mount a retained report surface with shell refresh, inventory refresh and Retry.
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{ doc?: Document }} [options]
 */
export function mountCodeAnalysisView(container, ctx, mb, options = {}) {
  const doc = options.doc ?? container.ownerDocument;
  void ensureCodeAnalysisStyles(doc);
  let currentPath = normalizeFolderPath(ctx.path);
  let state = createInitialState();
  /** @type {Record<string, unknown> | null} */
  let report = null;
  /** @type {string | null} */
  let loadError = null;
  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let requestSeq = 0;
  /** @type {AbortController | null} */
  let activeAbort = null;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let debounceTimer = null;
  const diagBodyId = `ca-diagnostics-body-${++diagnosticsIdSeq}`;
  const root = el(doc, "div", { class: "ca-root" });
  const controls = el(doc, "div", { class: "ca-controls" });
  const statusRegion = el(doc, "div", {
    class: "ca-status-region",
    "aria-live": "polite",
    tabindex: "-1",
  });
  const content = el(doc, "div", { class: "ca-report" });
  container.textContent = "";
  root.append(controls, statusRegion, content);
  container.append(root);

  if (mb.sourceKind?.() !== "git_revision" && mb.filterControls) {
    const checkSlot = el(doc, "span", { class: "ca-chip-slot" });
    checkSlot.innerHTML = mb.filterControls.checkHtml({
      key: "ca-include-ignored",
      label: "Show ignored",
      checked: false,
    });
    controls.append(checkSlot);
  } else {
    controls.hidden = true;
  }
  const unbindControls = mb.filterControls?.bind(controls, {
    onToggle(key, checked) {
      if (key !== "ca-include-ignored" || disposed) {
        return;
      }
      state = withControl(state, { ignored: checked ? "include" : "exclude" });
      void fetchData({ fresh: false });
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

  /** The SDK formats measured integers. It would turn a missing value into a zero.
   * @param {number | null} value
   */
  function formatCount(value) {
    return value === null ? "—" : mb.formatInteger(value);
  }

  function renderReport() {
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
        const swatch = el(doc, "span", { class: "ca-swatch", "aria-hidden": "true" });
        applyDistributionColor(swatch, mb, row.language);
        const label = el(
          doc,
          "th",
          { scope: "row", class: "ca-language-label" },
          el(doc, "span", { class: "ca-swatch-label" }, swatch, family?.label ?? row.language),
        );
        if (row.coverageText) {
          label.append(el(doc, "span", { class: "ca-row-coverage", text: row.coverageText }));
        }
        const tr = el(doc, "tr", { "data-language": row.language }, label);
        for (const value of [row.codeLines, row.commentLines, row.blankLines]) {
          tr.append(el(doc, "td", { class: "data-num", text: formatCount(value) }));
        }
        tr.append(el(doc, "td", { class: "data-num", text: formatPercent(row.share) }));
        body.append(tr);
      }
      table.append(body);
      languageSection.append(el(doc, "div", { class: "ca-table-wrap" }, table));
    }
    content.append(languageSection);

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
        list.append(
          el(
            doc,
            "li",
            { class: `ca-folder-row${row.isOther ? " ca-folder-other" : ""}` },
            el(doc, "span", { class: "ca-folder-name", text: row.name }),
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
      content.append(folderSection);
    }
    renderDiagnostics();
  }

  function renderDiagnostics() {
    const diagnostics = buildDiagnosticsModel(report);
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
    body.append(list);
    trigger.addEventListener("click", () => {
      state = withControl(state, { diagnosticsOpen: !state.diagnosticsOpen });
      trigger.setAttribute("aria-expanded", String(state.diagnosticsOpen));
      body.hidden = !state.diagnosticsOpen;
      diagnosticSection.classList.toggle("ca-diagnostics-collapsed", !state.diagnosticsOpen);
    });
    diagnosticSection.append(el(doc, "h2", { class: "section-heading" }, trigger), body);
    content.append(diagnosticSection);
    if (!suspended && doc.activeElement === statusRegion) {
      trigger.focus({ preventScroll: true });
    }
  }

  function renderStatus() {
    statusRegion.textContent = "";
    root.setAttribute("aria-busy", String(!report && !loadError));
    if (loadError) {
      const retry = el(doc, "button", { class: "btn ca-retry-btn", type: "button", text: "Retry" });
      retry.addEventListener("click", () => void fetchData({ fresh: true }));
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
    } else if (!report) {
      statusRegion.append(mb.createLoadingProgress("missing", "Loading code analysis", doc));
    }
  }

  function retireReport() {
    // Keep focus inside Code while Diagnostics or Retry is absent. Hand it back
    // only if the user has not moved elsewhere during the request.
    const hadFocus =
      content.contains(doc.activeElement) || statusRegion.contains(doc.activeElement);
    activeAbort?.abort();
    activeAbort = null;
    requestSeq += 1;
    report = null;
    loadError = null;
    renderReport();
    renderStatus();
    if (hadFocus && !suspended) {
      statusRegion.focus({ preventScroll: true });
    }
  }

  /** @param {{ fresh: boolean }} requestOptions */
  async function fetchData(requestOptions) {
    if (disposed) {
      return;
    }
    retireReport();
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const controller = new AbortController();
    activeAbort = controller;
    const seq = requestSeq;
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
      report = /** @type {Record<string, unknown>} */ (result);
      renderReport();
    } catch (error) {
      if (disposed || seq !== requestSeq || controller.signal.aborted) {
        return;
      }
      report = null;
      renderReport();
      loadError = errorMessage(error);
      const errorCopy = renderStatus();
      // Recovery details must not delay the primary error or survive a scope change.
      try {
        const status = /** @type {{ remedy?: { text?: unknown, command?: unknown } }} */ (
          await mb.fetchPluginData(
            "code-analysis",
            "status",
            { fresh: "1" },
            {
              signal: controller.signal,
            },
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
    if (!disposed && seq === requestSeq) {
      activeAbort = null;
      if (!loadError) {
        renderStatus();
      }
    }
  }

  const unsubscribeInventory = mb.onInventoryChange?.(() => {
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
      void fetchData({ fresh: true });
    }, INVENTORY_REFRESH_DEBOUNCE_MS);
  });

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
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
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
      activeAbort?.abort();
      activeAbort = null;
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      unsubscribeInventory?.();
      unbindControls?.();
    },
    /** @param {MetabrowserPublicRenderContext} next */
    async refresh(next) {
      if (disposed) {
        return false;
      }
      currentPath = normalizeFolderPath(next.path);
      await fetchData({ fresh: true });
      return !disposed;
    },
  });
}
