// Structured (JSON/YAML) built-in plugin.
//
// Owns kind "structured" (declared in manifest.toml for the three
// extensions .json / .yaml / .yml at priority 0). Three views:
//   ("structured", "tree")   — virtualized YAML-styled tree
//   ("structured", "table")  — ordered node table or record grid (default)
//   ("structured", "source") — raw text via mb.renderSourceView
//
// Exports the renderer + helpers from this module so other plugins
// (agent-log per-event payloads, a rendered diff's trees) can mount a
// tree without duplicating the logic: a plugin that declares
// `requires = ["structured"]` reads them with
// `await mb.plugins.load("structured")` (docs/plugin-sdk-reference.md,
// "Declared Dependencies").
const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser structured plugin: window.metabrowser missing — SDK not loaded");
}

// The SDK loads the shared Tree library for this adapter and other embedding views.
const tree = await mb.loadStructuredTree();
const { renderInlineTree, expansion } = tree;

// Track the currently mounted tree-view instance so dispose can
// tear down its scroll listener when the preview pane is replaced.
let _activeTreeHandle = null;

// Bounded LRU cache of `/api/plugin/structured/parsed` payloads warmed during T2 idle while
// `table` (`Values`) is mounted, so switching to `Tree` renders synchronously with 0 fetches.
const PARSED_TREE_CACHE_MAX = 8;
/** @type {Map<string, { data?: any, pending?: Promise<any> }>} */
const parsedTreeCache = new Map();
let parsedTreeCacheGeneration = 0;

/** @param {unknown} raw @returns {string} */
function readParsedRevision(raw) {
  if (!raw || typeof raw !== "object") {
    return "";
  }
  const rec = /** @type {Record<string, unknown>} */ (raw);
  if (typeof rec.mtime_hash === "string" && rec.mtime_hash) {
    return rec.mtime_hash;
  }
  if (typeof rec.etag === "string" && rec.etag) {
    return rec.etag;
  }
  return "";
}

/** @param {string} path @param {string} [revision] @returns {string} */
function parsedTreeCacheKey(path, revision = "") {
  return `${path}\0${revision}`;
}

/**
 * Evict cached `/parsed` payloads for *target* path(s), or clear the entire cache when omitted.
 *
 * @param {string | readonly string[] | null} [target]
 */
export function clearParsedTreeCache(target = null) {
  parsedTreeCacheGeneration += 1;
  if (!target) {
    parsedTreeCache.clear();
    return;
  }
  const paths = typeof target === "string" ? [target] : Array.isArray(target) ? target : [];
  if (paths.length === 0) {
    parsedTreeCache.clear();
    return;
  }
  const pathSet = new Set(paths);
  for (const key of [...parsedTreeCache.keys()]) {
    const sep = key.indexOf("\0");
    const entryPath = sep === -1 ? key : key.slice(0, sep);
    if (pathSet.has(entryPath)) {
      parsedTreeCache.delete(key);
    }
  }
}

/**
 * Synchronously inspect a cached `/parsed` entry, promoting LRU recency on hit.
 *
 * @param {string} path
 * @param {string} [revision]
 * @returns {any | undefined}
 */
export function peekParsedTreeCache(path, revision = "") {
  const key = parsedTreeCacheKey(path, revision);
  const entry = parsedTreeCache.get(key);
  if (!entry || entry.data === undefined) {
    return undefined;
  }
  parsedTreeCache.delete(key);
  parsedTreeCache.set(key, entry);
  return entry.data;
}

/** @param {string} key @param {{ data?: any, pending?: Promise<any> }} entry */
function touchParsedTreeEntry(key, entry) {
  parsedTreeCache.delete(key);
  parsedTreeCache.set(key, entry);
  while (parsedTreeCache.size > PARSED_TREE_CACHE_MAX) {
    const oldest = parsedTreeCache.keys().next().value;
    if (oldest === undefined) {
      break;
    }
    parsedTreeCache.delete(oldest);
  }
}

/**
 * Fetch `/api/plugin/structured/parsed` into the bounded LRU cache with single-flight coalescing.
 *
 * @param {string} path
 * @param {string} [revision]
 * @param {AbortSignal} [signal]
 * @returns {Promise<any>}
 */
export function prefetchParsedTree(path, revision = "", signal) {
  const key = parsedTreeCacheKey(path, revision);
  const existing = parsedTreeCache.get(key);
  if (existing) {
    touchParsedTreeEntry(key, existing);
    if (existing.data !== undefined) {
      return Promise.resolve(existing.data);
    }
    if (existing.pending) {
      return existing.pending;
    }
  }
  const startedGen = parsedTreeCacheGeneration;
  /** @type {{ data?: any, pending?: Promise<any> }} */
  const entry = {};
  const pending = Promise.resolve(
    mb.fetchPluginData("structured", "parsed", { path }, signal ? { signal } : undefined),
  )
    .then((data) => {
      if (parsedTreeCacheGeneration === startedGen && parsedTreeCache.get(key) === entry) {
        entry.data = data;
        entry.pending = undefined;
      } else if (parsedTreeCache.get(key) === entry) {
        parsedTreeCache.delete(key);
      }
      return data;
    })
    .catch((err) => {
      if (parsedTreeCache.get(key) === entry) {
        parsedTreeCache.delete(key);
      }
      throw err;
    });
  entry.pending = pending;
  touchParsedTreeEntry(key, entry);
  return pending;
}

/**
 * Register a T2 idle warmup to prefetch `/parsed` for *path* while `table` is mounted.
 *
 * @param {string} path
 * @param {string} revision
 * @returns {(() => void) | null}
 */
function scheduleParsedTreeWarmup(path, revision) {
  if (!path || peekParsedTreeCache(path, revision) !== undefined) {
    return null;
  }
  const run = (/** @type {{signal?: AbortSignal}} */ ctx) => {
    if (ctx?.signal?.aborted) {
      return;
    }
    return prefetchParsedTree(path, revision, ctx?.signal).catch(() => undefined);
  };
  const warmup = /** @type {any} */ (mb)?.warmup;
  if (warmup && typeof warmup.registerWarmup === "function") {
    try {
      return warmup.registerWarmup("T2", `structured:parsed:${path}`, run, {
        scope: `file:${path}`,
      });
    } catch {
      // Fall back to `mb.whenIdle` below.
    }
  }
  if (typeof mb.whenIdle === "function") {
    try {
      return mb.whenIdle(() => {
        void run({});
      });
    } catch {
      return null;
    }
  }
  return null;
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("metabrowser:file-cache-cleared", (event) => {
    const detail = /** @type {CustomEvent<{path?: string, paths?: string[]}>} */ (event).detail;
    if (Array.isArray(detail?.paths) && detail.paths.length > 0) {
      clearParsedTreeCache(detail.paths);
    } else if (typeof detail?.path === "string" && detail.path.length > 0) {
      clearParsedTreeCache(detail.path);
    } else {
      clearParsedTreeCache(null);
    }
  });
  window.addEventListener("metabrowser:pin-changed", () => {
    clearParsedTreeCache(null);
  });
}

// Use the host's generic Source renderer rather than depending on another
// kind's lazily loaded plugin. Used both for the explicit Source view and as
// the fallback when a file cannot be parsed.
function renderSourceFallback(container, ctx) {
  const raw =
    ctx.raw && typeof ctx.raw === "object"
      ? /** @type {Record<string, unknown> & {content?: string, ext?: string}} */ (ctx.raw)
      : {};
  mb.perf.measure("renderStructured:source", () => {
    mb.renderSourceView(container, raw);
  });
}

function renderTree(container, ctx) {
  return mb.perf.measure("renderStructured:tree", async () => {
    const path = ctx.path ?? "";
    const revision = readParsedRevision(ctx.raw);
    let data = peekParsedTreeCache(path, revision);
    if (data === undefined) {
      try {
        const key = parsedTreeCacheKey(path, revision);
        const existing = parsedTreeCache.get(key);
        if (existing?.pending) {
          try {
            data = await existing.pending;
          } catch (err) {
            const errName =
              err && typeof err === "object"
                ? /** @type {{name?: string}} */ (err).name
                : undefined;
            const isAbort =
              errName === "AbortError" ||
              window.MetabrowserRequestErrors?.isAbortError?.(err) === true;
            if (!isAbort) {
              throw err;
            }
          }
        }
        if (data === undefined) {
          data = await prefetchParsedTree(path, revision);
        }
      } catch (err) {
        // The fetch may resolve after the user has navigated away;
        // the shell detaches our container before mounting the next
        // file's pane. Writing to a detached node is harmless but
        // listeners we'd attach below would never get disposed.
        if (!container.isConnected) {
          return;
        }
        console.warn("structured data load failed", err);
        const row = container.ownerDocument.createElement("div");
        row.className = "notice-row";
        const notice = container.ownerDocument.createElement("div");
        notice.className = "notice";
        notice.dataset.severity = "error";
        notice.setAttribute("role", "alert");
        notice.textContent = "The Tree view could not be loaded.";
        const action = container.ownerDocument.createElement("button");
        action.type = "button";
        action.className = "btn";
        action.textContent = "View Source";
        action.addEventListener(
          "click",
          () => void mb.navigation.open({ path: ctx.path }, { viewId: "source" }),
        );
        row.append(notice, action);
        container.replaceChildren(row);
        return;
      }
    }
    if (!container.isConnected) {
      return;
    }

    // A syntax error or an oversize file should never be a dead end:
    // silently fall back to the syntax-highlighted source view so the
    // file always renders as plain text rather than an error banner.
    if (data.parse_error || data.truncated) {
      return renderSourceFallback(container, ctx);
    }
    // Wrap so the host's copy-as-YAML button frames the tree.
    // The copy delegate reads a hidden <code> child; we stash the
    // canonical YAML there.
    const wrapper = window.document.createElement("div");
    wrapper.className = "content-copy-wrap";
    const copyBtn = window.document.createElement("button");
    copyBtn.className = "icon-btn icon-btn-reveal icon-btn-overlay content-copy-btn";
    copyBtn.type = "button";
    // The SDK's delegated copy listener runs it; it reads the hidden <code> below.
    copyBtn.setAttribute("data-mb-copy", "wrap");
    mb.ownDelegate(copyBtn);
    copyBtn.setAttribute("data-tip-text", "Copy as YAML");
    copyBtn.setAttribute("aria-label", "Copy as YAML");
    copyBtn.innerHTML = mb.icons.copy || "Copy";
    wrapper.appendChild(copyBtn);
    const copyPayload = window.document.createElement("code");
    copyPayload.style.display = "none";
    copyPayload.textContent = data.pretty_yaml || "";
    wrapper.appendChild(copyPayload);
    const treeMount = window.document.createElement("div");
    treeMount.className = "structured-tree-mount";
    wrapper.appendChild(treeMount);

    container.innerHTML = "";
    container.appendChild(wrapper);

    _activeTreeHandle = renderInlineTree(treeMount, data.parsed, {
      virtualize: true,
      initialExpansion: "standalone",
    });
  });
}

function disposeTree() {
  if (_activeTreeHandle && typeof _activeTreeHandle.dispose === "function") {
    _activeTreeHandle.dispose();
  }
  _activeTreeHandle = null;
}

// The stable embedding contract: what a plugin that requires this one gets from
// `mb.plugins.load("structured")`.
export const materializeRows = tree.materializeRows;
export const renderRowHtml = tree.renderRowHtml;
export const formatValue = tree.formatValue;
export const generateStructuredPreview = tree.generateStructuredPreview;
export const calculateOptimalExpansion = tree.calculateOptimalExpansion;
export { expansion, renderInlineTree, renderSourceFallback as renderSource, renderTree };

// The Table view delegates qualifying roots to the shared record grid.

/**
 * @typedef {{
 *   mountTable: typeof import("../table/table-view.js").mountTable,
 * }} TableExports
 */

/** @type {Promise<TableExports> | null} */
let table = null;

// A record's value is at most TABLE_RECORD_VALUE_BYTES of JSON, and its tree is
// drawn whole, not virtualized. Its first draw opens a flat list whole: in headless
// Chrome a record holding a list of 12,750 integers (65,391 bytes of JSON, the
// largest the bound passes) drew 12,751 rows in 0.64 s, where a list of 50 took
// 0.03 s, and expanding it again after a collapse took 0.5 s (load average 2.5,
// 2026-11-20).
/** @param {HTMLElement} host @param {unknown} value */
export function renderRecordValue(host, value) {
  const mount = host.ownerDocument.createElement("div");
  mount.className = "structured-tree-mount";
  host.append(mount);
  return renderInlineTree(mount, value, { virtualize: false });
}

mb.registerView("structured", "table", {
  /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} ctx */
  async render(container, ctx) {
    const path = ctx.path ?? "";
    /** @type {string | undefined} */
    let revision = readParsedRevision(ctx.raw) || undefined;
    /** @type {ReturnType<typeof mb.createStructuredPageReader> | undefined} */
    let reader;
    const pages = () => (reader ??= mb.createStructuredPageReader(path, { revision }));
    const resetReader = () => {
      revision = undefined;
      reader = undefined;
    };
    const tableHandle = await mb.mountStructuredNodeTable(
      container,
      async (...args) => (await pages()).table(...args),
      {
        initialExpansion: "standalone",
        openSource: () => void mb.navigation.open({ path }, { viewId: "source" }),
        copyRow: async (...args) => (await pages()).copyRow(...args),
        loadMore: async (...args) => (await pages()).loadMore(...args),
        async mountRecords(host, createRowCopy) {
          table ??= /** @type {Promise<TableExports>} */ (mb.plugins.load("table"));
          const { mountTable } = await table;
          return mountTable(host, {
            path,
            renderJson: renderRecordValue,
            onGenerationChange: resetReader,
            rowAction: createRowCopy
              ? {
                  label: "Copy record",
                  render(_key, position) {
                    return position === null
                      ? null
                      : createRowCopy(`Copy record ${position}`, {
                          document: 0,
                          path: [position - 1],
                          offset: 0,
                        });
                  },
                }
              : undefined,
          });
        },
      },
    );
    let cancelWarmup =
      container.isConnected !== false ? scheduleParsedTreeWarmup(path, revision) : null;
    if (
      tableHandle &&
      typeof tableHandle === "object" &&
      typeof tableHandle.dispose === "function"
    ) {
      const origDispose = tableHandle.dispose.bind(tableHandle);
      return Object.assign(Object.create(Object.getPrototypeOf(tableHandle)), tableHandle, {
        dispose() {
          cancelWarmup?.();
          cancelWarmup = null;
          return origDispose();
        },
      });
    }
    return tableHandle;
  },
});

mb.registerView("structured", "tree", {
  render: renderTree,
  dispose: disposeTree,
});
mb.registerView("structured", "source", {
  render: renderSourceFallback,
});
