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

// Track mounted tree-view instances and mount generations per container so dispose
// tears down scroll listeners and aborts any in-flight on-demand Copy-as-YAML fetch
// without clobbering retained panes or letting a stale async render overwrite a newer one.
/** @type {WeakMap<HTMLElement, { dispose: () => void }>} */
const _treeHandles = new WeakMap();
/** @type {WeakMap<HTMLElement, number>} */
const _treeMountSeq = new WeakMap();

/** @param {HTMLElement} container @returns {number} */
function nextTreeMountSeq(container) {
  const next = (_treeMountSeq.get(container) ?? 0) + 1;
  _treeMountSeq.set(container, next);
  return next;
}

// Bounded LRU cache of `/api/plugin/structured/parsed` payloads warmed during T2 idle while
// `table` (`Values`) is mounted, so switching to `Tree` renders synchronously with 0 fetches.
const PARSED_TREE_CACHE_MAX = 8;
/**
 * @typedef {{
 *   controller: AbortController | null,
 *   consumers: number,
 *   settled: boolean,
 *   invalidated: boolean,
 *   promise: Promise<any>,
 *   attach: (signal?: AbortSignal) => Promise<any>,
 * }} ParsedTreeInFlight
 */
/** @typedef {{ path: string, data?: any, inFlight?: ParsedTreeInFlight }} ParsedTreeCacheEntry */
/** @type {Map<string, ParsedTreeCacheEntry>} */
const parsedTreeCache = new Map();

/** @returns {Error} */
function createAbortError() {
  const err = new Error("Aborted");
  err.name = "AbortError";
  return err;
}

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
 * Check whether an invalidation path *changed* covers a cached file *entryPath*.
 *
 * @param {string} entryPath
 * @param {string} changed
 * @returns {boolean}
 */
function pathMatchesInvalidation(entryPath, changed) {
  return changed === "" || entryPath === changed || entryPath.startsWith(`${changed}/`);
}

/**
 * Evict cached `/parsed` payloads for *target* path(s), or clear the entire cache when omitted.
 * Marks only matching in-flight entries as invalidated so unrelated in-flight warmups continue.
 *
 * @param {string | readonly string[] | null} [target]
 */
export function clearParsedTreeCache(target = null) {
  if (!target) {
    for (const entry of parsedTreeCache.values()) {
      if (entry.inFlight) {
        entry.inFlight.invalidated = true;
      }
    }
    parsedTreeCache.clear();
    return;
  }
  const paths = typeof target === "string" ? [target] : Array.isArray(target) ? target : [];
  if (paths.length === 0) {
    for (const entry of parsedTreeCache.values()) {
      if (entry.inFlight) {
        entry.inFlight.invalidated = true;
      }
    }
    parsedTreeCache.clear();
    return;
  }
  for (const [key, entry] of [...parsedTreeCache.entries()]) {
    if (
      paths.some(
        (changed) => typeof changed === "string" && pathMatchesInvalidation(entry.path, changed),
      )
    ) {
      if (entry.inFlight) {
        entry.inFlight.invalidated = true;
      }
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

/** @param {string} key @param {ParsedTreeCacheEntry} entry */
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
 * Fetch `/api/plugin/structured/parsed` into the bounded LRU cache with ref-counted
 * single-flight coalescing so T2 abort never cancels an interactive `Tree` click that joined.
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
    if (existing.inFlight) {
      return existing.inFlight.attach(signal);
    }
  }
  if (signal?.aborted) {
    return Promise.reject(createAbortError());
  }
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  /** @type {ParsedTreeInFlight} */
  const inFlight = {
    controller,
    consumers: 0,
    settled: false,
    invalidated: false,
    promise: Promise.resolve(undefined),
    attach(consumerSignal) {
      if (consumerSignal?.aborted) {
        return Promise.reject(createAbortError());
      }
      inFlight.consumers += 1;
      let released = false;
      /** @type {(() => void) | null} */
      let onAbort = null;
      const release = () => {
        if (released) {
          return;
        }
        released = true;
        if (consumerSignal && onAbort) {
          consumerSignal.removeEventListener("abort", onAbort);
        }
        inFlight.consumers = Math.max(0, inFlight.consumers - 1);
        if (inFlight.consumers === 0 && !inFlight.settled) {
          inFlight.controller?.abort();
        }
      };
      if (!consumerSignal) {
        return inFlight.promise.finally(release);
      }
      return new Promise((resolve, reject) => {
        onAbort = () => {
          release();
          reject(createAbortError());
        };
        consumerSignal.addEventListener("abort", onAbort, { once: true });
        inFlight.promise.then(
          (val) => {
            release();
            resolve(val);
          },
          (err) => {
            release();
            reject(err);
          },
        );
      });
    },
  };
  /** @type {ParsedTreeCacheEntry} */
  const entry = { path, inFlight };
  inFlight.promise = Promise.resolve(
    mb.fetchPluginData(
      "structured",
      "parsed",
      { path },
      controller ? { signal: controller.signal } : undefined,
    ),
  )
    .then((data) => {
      inFlight.settled = true;
      if (!inFlight.invalidated && parsedTreeCache.get(key) === entry) {
        entry.data = data;
        entry.inFlight = undefined;
      } else if (parsedTreeCache.get(key) === entry) {
        parsedTreeCache.delete(key);
      }
      return data;
    })
    .catch((err) => {
      inFlight.settled = true;
      if (parsedTreeCache.get(key) === entry) {
        parsedTreeCache.delete(key);
      }
      throw err;
    });
  touchParsedTreeEntry(key, entry);
  return inFlight.attach(signal);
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

if (typeof mb.onInventoryChange === "function") {
  mb.onInventoryChange((paths) => {
    clearParsedTreeCache(paths);
  });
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
  const seq = nextTreeMountSeq(container);
  const isCurrent = () => container.isConnected && _treeMountSeq.get(container) === seq;
  return mb.perf.measure("renderStructured:tree", async () => {
    const path = ctx.path ?? "";
    const revision = readParsedRevision(ctx.raw);
    let data = peekParsedTreeCache(path, revision);
    if (data === undefined) {
      try {
        const key = parsedTreeCacheKey(path, revision);
        const existing = parsedTreeCache.get(key);
        if (existing?.inFlight) {
          try {
            data = await existing.inFlight.attach();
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
          if (!isCurrent()) {
            return;
          }
        }
        if (data === undefined) {
          // Only store a fresh miss in `parsedTreeCache` when the caller supplied a file
          // revision; unversioned direct mounts (e.g. synthetic fixtures without `mtime_hash`)
          // fetch cleanly without latching stale payloads across mounts.
          data = revision
            ? await prefetchParsedTree(path, revision)
            : await mb.fetchPluginData("structured", "parsed", { path });
        }
      } catch (err) {
        // The fetch may resolve after the user has navigated away or a newer render
        // or dispose took ownership of this container.
        if (!isCurrent()) {
          return;
        }
        _treeHandles.get(container)?.dispose();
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
    if (!isCurrent()) {
      return;
    }

    // A syntax error or an oversize file should never be a dead end:
    // silently fall back to the syntax-highlighted source view so the
    // file always renders as plain text rather than an error banner.
    if (data.parse_error || data.truncated) {
      _treeHandles.get(container)?.dispose();
      return renderSourceFallback(container, ctx);
    }
    // Wrap so the host's on-demand Copy-as-YAML button frames the tree.
    // Canonical YAML is fetched lazily via `?projection=yaml` on first click
    // and cached for this mounted Tree instance so opening Tree pays zero
    // serialization cost.
    const doc = container.ownerDocument || window.document;
    const wrapper = doc.createElement("div");
    wrapper.className = "content-copy-wrap";
    const copyController = new AbortController();
    if (data.yaml_available !== false && typeof mb.createCopyButton === "function") {
      /** @type {string | null} */
      let cachedYaml = null;
      const yamlRevision =
        typeof data.mtime_hash === "string" && data.mtime_hash ? data.mtime_hash : "";
      const readYaml = async (/** @type {AbortSignal} */ signal) => {
        if (cachedYaml !== null) {
          return cachedYaml;
        }
        /** @type {Record<string, string>} */
        const params = { path, projection: "yaml" };
        if (yamlRevision) {
          params.mtime_hash = yamlRevision;
        }
        const yamlData = await mb.fetchPluginData("structured", "parsed", params, { signal });
        if (
          !yamlData ||
          yamlData.parse_error ||
          yamlData.truncated ||
          yamlData.yaml_truncated ||
          typeof yamlData.pretty_yaml !== "string" ||
          yamlData.pretty_yaml.length === 0
        ) {
          throw new Error("Copy as YAML is unavailable for this file.");
        }
        cachedYaml = yamlData.pretty_yaml;
        return cachedYaml;
      };
      const copyBtn = await mb.createCopyButton(
        doc,
        "Copy as YAML",
        readYaml,
        copyController.signal,
      );
      if (!isCurrent()) {
        copyController.abort();
        return;
      }
      copyBtn.className = "icon-btn icon-btn-reveal icon-btn-overlay content-copy-btn";
      wrapper.appendChild(copyBtn);
    }
    const treeMount = doc.createElement("div");
    treeMount.className = "structured-tree-mount";
    wrapper.appendChild(treeMount);

    _treeHandles.get(container)?.dispose();
    container.innerHTML = "";
    container.appendChild(wrapper);

    const inlineHandle = renderInlineTree(treeMount, data.parsed, {
      virtualize: true,
      initialExpansion: "standalone",
    });

    let disposed = false;
    const handle = {
      dispose() {
        if (disposed) {
          return;
        }
        disposed = true;
        copyController.abort();
        if (inlineHandle && typeof inlineHandle.dispose === "function") {
          inlineHandle.dispose();
        }
        if (_treeHandles.get(container) === handle) {
          _treeHandles.delete(container);
        }
      },
    };
    _treeHandles.set(container, handle);
    return handle;
  });
}

/** @param {HTMLElement | null | undefined} container */
function disposeTree(container) {
  if (!container) {
    return;
  }
  nextTreeMountSeq(container);
  _treeHandles.get(container)?.dispose();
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

/** @returns {Promise<TableExports>} */
function loadTableModule() {
  table ??= /** @type {Promise<TableExports>} */ (mb.plugins.load("table"));
  const pending = table;
  return pending.catch((err) => {
    if (table === pending) {
      table = null;
    }
    throw err;
  });
}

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

/** @param {string} value */
function normalizePath(value) {
  return value.replace(/^\/+|\/+$/g, "");
}

/** @param {string} value */
function pathBasename(value) {
  const clean = normalizePath(value);
  const slash = clean.lastIndexOf("/");
  return slash >= 0 ? clean.slice(slash + 1) : clean;
}

/** @param {string} pointer */
function pointerLabel(pointer) {
  if (!pointer.startsWith("/")) {
    return pointer;
  }
  return pointer
    .slice(1)
    .split("/")
    .map((seg) => seg.replace(/~1/g, "/").replace(/~0/g, "~") || '""')
    .join(" / ");
}

mb.registerView("structured", "table", {
  /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} ctx */
  async render(container, ctx) {
    const path = ctx.path ?? "";
    /** @type {string | undefined} */
    let revision = readParsedRevision(ctx.raw) || undefined;
    /** @type {ReturnType<typeof mb.createStructuredPageReader> | undefined} */
    let reader;
    /** @type {{revision: string | undefined, items: ReadonlyArray<{id: string, label: string, estimate?: number | null}>} | null} */
    let cachedSiblings = null;
    const pages = () => (reader ??= mb.createStructuredPageReader(path, { revision }));
    const resetReader = () => {
      revision = undefined;
      reader = undefined;
      cachedSiblings = null;
    };
    async function loadSiblingTables() {
      if (cachedSiblings && cachedSiblings.revision === revision) {
        return cachedSiblings.items;
      }
      try {
        const answer = await mb.fetchPluginData("table", "tables", { path });
        const raw = Array.isArray(answer?.tables) ? answer.tables : [];
        const items = raw
          .filter((entry) => entry && typeof entry.id === "string" && entry.id.startsWith("/"))
          .map((entry) => ({
            id: entry.id,
            label:
              typeof entry.label === "string" && entry.label ? entry.label : pointerLabel(entry.id),
            estimate: typeof entry.estimate === "number" ? entry.estimate : null,
          }));
        cachedSiblings = { revision, items };
        return items;
      } catch {
        return [];
      }
    }
    /** @returns {string | null} */
    function selectedTable() {
      const current = mb.navigation?.current?.();
      if (!current || normalizePath(current.path) !== normalizePath(path)) {
        return null;
      }
      const value = new URLSearchParams(current.query ?? "").get("table");
      return value ? value : null;
    }

    /** @param {string} pointer */
    function tableAddress(pointer) {
      return { path, query: new URLSearchParams({ table: pointer }).toString() };
    }

    /** @param {{path: string, query?: string}} target @param {{state?: Record<string, unknown> | null}} [options] */
    function openTarget(target, options) {
      const navOptions =
        options?.state !== undefined
          ? { viewId: "table", state: options.state }
          : { viewId: "table" };
      void mb.navigation
        .open(
          target.query ? { path: target.path, query: target.query } : { path: target.path },
          navOptions,
        )
        .then(() => sync())
        .catch((err) => {
          console.warn("structured table navigation failed", err);
        });
    }

    /** @type {{ready?: Promise<void>, dispose?: () => void, suspend?: () => void, resume?: () => void} | null} */
    let active = null;
    /** @type {string | null | undefined} */
    let currentTable;
    /** @type {string | null | undefined} */
    let mountingTable;
    let mountSeq = 0;
    let suspended = false;
    let disposed = false;
    /** @type {(() => void) | null} */
    let cancelWarmup =
      container.isConnected !== false ? scheduleParsedTreeWarmup(path, revision ?? "") : null;

    function stopWarmup() {
      cancelWarmup?.();
      cancelWarmup = null;
    }

    async function sync() {
      if (disposed || suspended) {
        return;
      }
      const pointer = selectedTable();
      if (active && pointer === currentTable && mountingTable === undefined) {
        return;
      }
      if (mountingTable !== undefined && pointer === mountingTable) {
        return;
      }
      const prevTable = currentTable;
      const seq = ++mountSeq;
      mountingTable = pointer;
      try {
        if (pointer !== null) {
          const [{ mountTable }, siblings] = await Promise.all([
            loadTableModule(),
            loadSiblingTables(),
          ]);
          if (disposed || suspended || seq !== mountSeq) {
            return;
          }
          active?.dispose?.();
          active = null;
          const host = container.ownerDocument.createElement("div");
          host.className = "table-view-mount";
          container.replaceChildren(host);
          currentTable = pointer;
          const matchedSibling = siblings.find((item) => item.id === pointer);
          const siblingTables = siblings.length > 1 && matchedSibling ? siblings : undefined;
          active = mountTable(host, {
            path,
            table: pointer,
            tableLabel: matchedSibling?.label ?? pointerLabel(pointer),
            catalogAddress: { path },
            catalogLabel: "Values",
            siblingTables,
            openCollectionAddress: openTarget,
            renderJson: renderRecordValue,
            onGenerationChange: resetReader,
          });
          if (seq === mountSeq) {
            mountingTable = undefined;
          }
          await active.ready;
          return;
        }

        if (prevTable !== null && prevTable !== undefined) {
          // Returning from a wrapped table (?table=) to Values: drop any cached
          // revision so a file edit that happened while viewing the table does
          // not trigger a stale-revision 409 on the Values projection.
          resetReader();
        }
        const host = container.ownerDocument.createElement("div");
        host.className = "table-view-mount";
        const mounted = await mb.mountStructuredNodeTable(
          host,
          async (...args) => (await pages()).table(...args),
          {
            initialExpansion: "standalone",
            openSource: () => void mb.navigation.open({ path }, { viewId: "source" }),
            copyRow: async (...args) => (await pages()).copyRow(...args),
            loadMore: async (...args) => (await pages()).loadMore(...args),
            openRecordTable(targetPointer) {
              openTarget(tableAddress(targetPointer));
            },
            recordTableHref:
              typeof mb.navigation?.href === "function"
                ? (targetPointer) => mb.navigation.href(tableAddress(targetPointer))
                : undefined,
            async mountRecords(recordHost, createRowCopy) {
              const { mountTable } = await loadTableModule();
              return mountTable(recordHost, {
                path,
                tableLabel: pathBasename(path),
                openCollectionAddress: openTarget,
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
        if (disposed || suspended || seq !== mountSeq) {
          mounted?.dispose?.();
          return;
        }
        active?.dispose?.();
        container.replaceChildren(host);
        currentTable = null;
        active = mounted;
        if (seq === mountSeq) {
          mountingTable = undefined;
        }
        await mounted?.ready;
      } finally {
        if (seq === mountSeq) {
          mountingTable = undefined;
        }
      }
    }

    const onNavigation = () => {
      if (!disposed && !suspended) {
        void sync();
      }
    };
    window.addEventListener?.("popstate", onNavigation);
    window.addEventListener?.("metabrowser:navigation-fragment", onNavigation);
    const initialReady = sync();
    return Object.freeze({
      ready: initialReady,
      suspend() {
        if (suspended || disposed) {
          return;
        }
        suspended = true;
        mountSeq += 1;
        mountingTable = undefined;
        stopWarmup();
        window.removeEventListener?.("popstate", onNavigation);
        window.removeEventListener?.("metabrowser:navigation-fragment", onNavigation);
        active?.suspend?.();
      },
      resume() {
        if (!suspended || disposed) {
          return;
        }
        suspended = false;
        window.addEventListener?.("popstate", onNavigation);
        window.addEventListener?.("metabrowser:navigation-fragment", onNavigation);
        if (
          container.isConnected !== false &&
          !cancelWarmup &&
          peekParsedTreeCache(path, revision ?? "") === undefined
        ) {
          cancelWarmup = scheduleParsedTreeWarmup(path, revision ?? "");
        }
        if (active && selectedTable() === currentTable) {
          active.resume?.();
        } else {
          void sync();
        }
      },
      dispose() {
        if (disposed) {
          return;
        }
        disposed = true;
        suspended = false;
        mountSeq += 1;
        mountingTable = undefined;
        stopWarmup();
        window.removeEventListener?.("popstate", onNavigation);
        window.removeEventListener?.("metabrowser:navigation-fragment", onNavigation);
        active?.dispose?.();
        active = null;
      },
    });
  },
});

mb.registerView("structured", "tree", {
  render: renderTree,
  dispose: disposeTree,
});
mb.registerView("structured", "source", {
  render: renderSourceFallback,
});
