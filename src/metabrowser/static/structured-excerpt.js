import { showStructuredNotice, structuredFailure } from "./structured-page-reader.js";

/** @typedef {import("./structured-node-table.js").Position} Position */
/** @typedef {ReturnType<typeof import("./structured-page-reader.js").createStructuredPageReader>} Pages */

let excerptId = 0;

/**
 * Mount the same views for a structured value embedded in another document.
 * The host supplies revision-pinned readers and owns the surrounding disclosure.
 * @param {HTMLElement} host
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   label: string,
 *   ext: string,
 *   path: string,
 *   pages: () => Promise<Pages>,
 *   initialExpansion?: MetabrowserStructuredInitialExpansion,
 *   scrollPanels?: boolean,
 *   tree?: {initialExpansion?: MetabrowserStructuredInitialExpansion, expandRoot?: boolean, indentChars?: number},
 *   readTree?: (position: Position, signal: AbortSignal) => unknown,
 *   openRecordTable?: (pointer: string) => void, // RFC 6901 JSON Pointer ("" for root array; "/" for root key "")
 *   recordTableHref?: (pointer: string) => string, // RFC 6901 JSON Pointer ("" for root array; "/" for root key "")
 * }} options
 */
export function mountStructuredExcerpt(host, mb, options) {
  const doc = host.ownerDocument;
  const id = `structured-excerpt-${++excerptId}`;
  const tabs = doc.createElement("div");
  tabs.className = "tab-bar structured-excerpt-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", options.label);

  /** @param {"Values" | "Tree" | "Source"} label */
  function makeTab(label) {
    const name = `${id}-${label.toLowerCase()}`;
    const tab = doc.createElement("button");
    tab.id = `${name}-tab`;
    tab.className = "tab-btn";
    tab.type = "button";
    tab.textContent = label;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", name);
    const panel = doc.createElement("div");
    panel.id = name;
    panel.className = "structured-excerpt-panel";
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", tab.id);
    panel.tabIndex = 0;
    tabs.append(tab);
    return { label, tab, panel };
  }

  const values = makeTab("Values");
  const tree = makeTab("Tree");
  const source = makeTab("Source");
  const views = [values, tree, source];
  host.replaceChildren(tabs, values.panel, tree.panel, source.panel);
  const pages = Promise.resolve().then(options.pages);
  let disposed = false;
  /** @type {ReturnType<typeof makeTab> | undefined} */
  let active;
  /** @type {Position} */
  let selection = { document: 0, path: [], offset: 0 };
  /** @type {{dispose(): void} | undefined} */
  let tableHandle;
  /** @type {{dispose?: () => void} | undefined} */
  let treeHandle;
  /** @type {AbortController | undefined} */
  let drawing;
  const originalSource = () =>
    void mb.navigation.open({ path: options.path }, { viewId: "source" });

  /** @param {ReturnType<typeof makeTab>} target */
  function setTabStop(target) {
    for (const view of views) {
      view.tab.tabIndex = view === target ? 0 : -1;
    }
  }

  /**
   * Hand the panel's tab stop to its native scrollport when the host requests it.
   * @param {ReturnType<typeof makeTab>} view
   * @param {string} selector
   */
  function setScrollportTabStop(view, selector) {
    if (!options.scrollPanels) {
      return;
    }
    /** @type {HTMLElement | null} */
    const scrollport = view.panel.querySelector(selector);
    if (scrollport) {
      scrollport.setAttribute("tabindex", "0");
      scrollport.setAttribute("role", "region");
      scrollport.setAttribute("aria-labelledby", view.tab.id);
      view.panel.tabIndex = -1;
      if (doc.activeElement === view.panel) {
        scrollport.focus({ preventScroll: true });
      }
    }
  }

  /** @param {ReturnType<typeof makeTab>} view @param {boolean} [focus] */
  async function select(view, focus = false) {
    if (disposed || view === active) {
      return;
    }
    const moveFocus = focus || active?.panel.contains(doc.activeElement);
    drawing?.abort();
    treeHandle?.dispose?.();
    treeHandle = undefined;
    if (active && active !== values) {
      active.panel.replaceChildren();
    }
    active = view;
    for (const item of views) {
      const selected = item === view;
      item.tab.classList.toggle("active", selected);
      item.tab.setAttribute("aria-selected", String(selected));
      item.panel.hidden = !selected;
    }
    setTabStop(view);
    if (moveFocus) {
      view.tab.focus({ preventScroll: true });
    }
    if (view === values) {
      return;
    }
    const attempt = new AbortController();
    drawing = attempt;
    const position = selection;
    const { label, panel } = view;
    panel.tabIndex = 0;
    try {
      if (view === source) {
        const page = await (await pages).source(position, attempt.signal);
        if (attempt.signal.aborted) {
          return;
        }
        if (typeof page.source_text !== "string") {
          showStructuredNotice(
            panel,
            structuredFailure(page, "Source"),
            originalSource,
            "View file in Source",
          );
          return;
        }
        mb.renderSourceView(
          panel,
          { content: page.source_text, ext: page.format === "json" ? ".json" : options.ext },
          { lineStart: 1, signal: attempt.signal },
        );
        setScrollportTabStop(view, "pre.source-excerpt > code");
        return;
      }
      const [structured, value] = await Promise.all([
        mb.loadStructuredTree(),
        options.readTree
          ? options.readTree(position, attempt.signal)
          : pages.then((reader) => reader.tree(position, attempt.signal)),
      ]);
      if (attempt.signal.aborted) {
        return;
      }
      const mount = doc.createElement("div");
      mount.className = "structured-tree-mount";
      panel.append(mount);
      treeHandle = structured.renderInlineTree(mount, value, {
        virtualize: true,
        initialExpansion: options.initialExpansion,
        ...options.tree,
      });
      setScrollportTabStop(view, ".tree-viewport");
    } catch (error) {
      if (!attempt.signal.aborted) {
        showStructuredNotice(
          panel,
          structuredFailure(error, label),
          view === source ? originalSource : () => void select(source),
          view === source ? "View file in Source" : "View Source",
        );
      }
    }
  }

  for (const [index, view] of views.entries()) {
    view.tab.addEventListener("click", () => void select(view, true));
    // Tree and Source can take time to load. Arrows move focus and the native
    // button activates the focused tab with Enter or Space.
    view.tab.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
        return;
      }
      let next;
      if (event.key === "Home") {
        next = 0;
      } else if (event.key === "End") {
        next = views.length - 1;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        const rtl = doc.defaultView?.getComputedStyle?.(tabs).direction === "rtl";
        const forward = (event.key === "ArrowRight") !== rtl;
        next = (index + (forward ? 1 : -1) + views.length) % views.length;
      } else {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      const target = views[next];
      setTabStop(target);
      target.tab.focus({ preventScroll: true });
    });
  }
  tabs.addEventListener("focusout", (event) => {
    if (active && !(event.relatedTarget instanceof Node && tabs.contains(event.relatedTarget))) {
      setTabStop(active);
    }
  });
  void select(values);
  void pages
    .then(({ table: readTable, copyRow }) =>
      disposed
        ? undefined
        : mb.mountStructuredNodeTable(values.panel, readTable, {
            copyRow,
            initialExpansion: options.initialExpansion,
            openRecordTable: options.openRecordTable,
            recordTableHref: options.recordTableHref,
            openSource(position) {
              selection = position;
              void select(source);
            },
            onSelect(position) {
              selection = position;
            },
          }),
    )
    .then((handle) => {
      if (disposed) {
        handle?.dispose();
      } else {
        tableHandle = handle;
      }
    })
    .catch((error) => {
      if (!disposed) {
        showStructuredNotice(
          values.panel,
          structuredFailure(error, "Values"),
          originalSource,
          "View file in Source",
        );
      }
    });
  return {
    dispose() {
      disposed = true;
      drawing?.abort();
      treeHandle?.dispose?.();
      tableHandle?.dispose();
      host.replaceChildren();
    },
  };
}
