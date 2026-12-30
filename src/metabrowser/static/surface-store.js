// Unified bounded surface retention store for #preview-pane.
//
// Owns the transition between staged, active, Tier 1 (connected-hidden), and
// Tier 2 (detached) preview surface hosts, bound to previewPane claim tokens.
// Loaded on demand via the `surface-store`, `main-tabs`, and `shell-tools`
// bundles so startup scripts stay at zero added bytes.

(() => {
  if (window.MetabrowserSurfaceStore) {
    return;
  }

  /**
   * Default surface retention budgets sized from Chrome `transitions.mjs`
   * measurements on the metabrowser repository corpus (2026-12-30, Chrome 159
   * headless, 1440×900, `.bench/perf-review-corpus`):
   * - Before bounding: retaining a 14,701-node highlighted `<pre><code>`
   *   (`files.revisit.source_large`) took 228 ms (214 ms synchronous layout)
   *   and pushed `files` journey `domNodes` to 82,225 (26,029 connected
   *   elements, 34.3 MB embedder heap).
   * - After setting `maxSingleSurfaceDomNodes` and `maxConnectedDomNodes` to
   *   10,000, `maxRetainedDomNodes` to 30,000, and `maxRetainedSurfaces` to 8
   *   (with weight invalidation after async `highlightCode()` and `mount()`):
   *   `files.revisit.source_large` dropped to 93 ms, `files` `domNodes` dropped
   *   57% to 35,099 (10,439 connected elements, 25.3 MB embedder heap), while
   *   6,527-node large Markdown (224 ms revisit), JSON (44 ms, 0 LoAF), small
   *   Markdown (33 ms, 0 LoAF), and history back (22 ms, 0 LoAF) stay retained.
   *
   * @type {Readonly<SurfaceStoreBudgets>}
   */
  const DEFAULT_BUDGETS = Object.freeze({
    /** Maximum Tier 1 connected-hidden surfaces alongside the active surface. */
    maxConnectedSurfaces: 3,
    /** Maximum aggregate DOM nodes across Tier 1 connected-hidden surfaces. */
    maxConnectedDomNodes: 10_000,
    /** Maximum total retained surfaces across active + Tier 1 + Tier 2. */
    maxRetainedSurfaces: 8,
    /** Maximum aggregate DOM nodes across all retained surfaces. */
    maxRetainedDomNodes: 30_000,
    /** Maximum aggregate raw payload bytes across all retained surfaces (8 MiB). */
    maxRetainedRawBytes: 8 * 1024 * 1024,
    /** Maximum aggregate decoded image + canvas backing bytes (32 MiB). */
    maxRetainedBackingBytes: 32 * 1024 * 1024,
    /** Single-surface DOM node ceiling above which a surface disposes on leave. */
    maxSingleSurfaceDomNodes: 10_000,
    /** Single-surface raw payload ceiling above which a surface disposes on leave (4 MiB). */
    maxSingleSurfaceRawBytes: 4 * 1024 * 1024,
  });

  /**
   * Kinds whose rendered DOM carries document-global heading IDs (vendored KPress
   * TOC `document.getElementById`) or unprefixed Mermaid `<defs>` marker IDs.
   * Demoting directly to Tier 2 (`host.remove()`) prevents ID collisions by
   * construction while retaining the parsed DOM tree.
   *
   * @type {ReadonlySet<string>}
   */
  const PREFER_DETACHED_KINDS = Object.freeze(
    new Set(["markdown", "mermaid", "pull-request", "pull-stack", "issue"]),
  );

  /**
   * Audited file and folder manifest kinds that are safe to retain across
   * navigations by default. Kinds not in this allowlist (`pdf`, `html`,
   * `agent-log`, `event-log`, `binary`, `sqlite`, and third-party plugins)
   * dispose on leave unless they explicitly opt in via `retainable: true`.
   *
   * @type {ReadonlySet<string>}
   */
  const RETAINABLE_FILE_KINDS = Object.freeze(
    new Set(["markdown", "text", "image", "folder", "delimited", "structured", "mermaid"]),
  );

  /** Dataset keys mirrored onto `#preview-pane` when a surface activates. */
  const MIRRORED_PANE_KEYS = [
    "activeView",
    "renderedPath",
    "printable",
    "printProfile",
    "renderRuntime",
    "kpressEnabled",
  ];

  /**
   * Return the active surface host inside `pane` if present, else fall back to
   * `pane` itself so non-wrapped test doubles work without crashing.
   *
   * @param {HTMLElement | null | undefined} pane
   * @returns {HTMLElement | null}
   */
  function activePreviewRoot(pane) {
    if (!pane) {
      return null;
    }
    const children = pane.children;
    if (children && typeof children.length === "number") {
      for (let i = 0; i < children.length; i += 1) {
        const child = /** @type {HTMLElement} */ (children[i]);
        if (
          child?.classList?.contains("preview-surface-host") &&
          child.dataset?.surfaceState === "active"
        ) {
          return child;
        }
      }
    }
    if (typeof pane.querySelector === "function") {
      try {
        const found = pane.querySelector(
          ':scope > .preview-surface-host[data-surface-state="active"]',
        );
        if (found) {
          return /** @type {HTMLElement} */ (found);
        }
      } catch {
        // Minimal DOM doubles may not support `:scope`.
      }
    }
    return pane;
  }

  /**
   * True when `el` is `#preview-pane` itself or the active surface host directly
   * mounted inside `#preview-pane`.
   *
   * @param {Element | null | undefined} el
   * @returns {boolean}
   */
  function isActivePreviewHost(el) {
    if (!el) {
      return false;
    }
    if (el.id === "preview-pane") {
      return true;
    }
    const htmlEl = /** @type {HTMLElement} */ (el);
    return Boolean(
      htmlEl.classList?.contains("preview-surface-host") &&
        htmlEl.dataset?.surfaceState === "active" &&
        htmlEl.parentElement?.id === "preview-pane",
    );
  }

  /**
   * True when `el` or any ancestor is a detached surface host currently retained
   * by the store (and not disposed). Runs in O(depth).
   *
   * @param {Element | null | undefined} el
   * @returns {boolean}
   */
  function isRetainedDetached(el) {
    /** @type {Node | null | undefined} */
    let current = el;
    while (current) {
      const htmlEl = /** @type {HTMLElement} */ (current);
      const dataset = htmlEl.dataset;
      if (dataset) {
        if (dataset.surfaceDisposed === "true") {
          return false;
        }
        if (dataset.surfaceRetained === "true") {
          return true;
        }
      } else if (typeof htmlEl.getAttribute === "function") {
        if (htmlEl.getAttribute("data-surface-disposed") === "true") {
          return false;
        }
        if (htmlEl.getAttribute("data-surface-retained") === "true") {
          return true;
        }
      }
      current = htmlEl.parentElement ?? htmlEl.parentNode;
    }
    return false;
  }

  /**
   * Measure image backing-store bytes under `host`, also tracking whether any
   * `<img>` element still has zero natural dimensions (e.g. still decoding).
   *
   * @param {Element} host
   * @returns {{ backingBytes: number; hasUnmeasuredImages: boolean }}
   */
  function measureImageBacking(host) {
    let backingBytes = 0;
    let hasUnmeasuredImages = false;
    const images = host.getElementsByTagName("img");
    if (images && typeof images.length === "number") {
      for (let i = 0; i < images.length; i += 1) {
        const img = /** @type {HTMLImageElement} */ (images[i]);
        const w =
          typeof img.naturalWidth === "number" && img.naturalWidth > 0 ? img.naturalWidth : 0;
        const h =
          typeof img.naturalHeight === "number" && img.naturalHeight > 0 ? img.naturalHeight : 0;
        if (w === 0 || h === 0) {
          hasUnmeasuredImages = true;
        }
        backingBytes += w * h * 4;
      }
    }
    return { backingBytes, hasUnmeasuredImages };
  }

  /**
   * Measure canvas backing-store bytes under `host`.
   *
   * @param {Element} host
   * @returns {{ backingBytes: number; hasCanvases: boolean }}
   */
  function measureCanvasBacking(host) {
    let backingBytes = 0;
    const canvases = host.getElementsByTagName("canvas");
    const hasCanvases = Boolean(
      canvases && typeof canvases.length === "number" && canvases.length > 0,
    );
    if (hasCanvases) {
      for (let i = 0; i < canvases.length; i += 1) {
        const canvas = /** @type {HTMLCanvasElement} */ (canvases[i]);
        const w = typeof canvas.width === "number" && canvas.width > 0 ? canvas.width : 0;
        const h = typeof canvas.height === "number" && canvas.height > 0 ? canvas.height : 0;
        backingBytes += w * h * 4;
      }
    }
    return { backingBytes, hasCanvases };
  }

  /**
   * Measure full composite weight and cache hints for a surface host.
   *
   * @param {Element | null | undefined} host
   * @param {number} [rawPayloadBytes]
   * @returns {{
   *   weight: SurfaceWeight;
   *   hasCanvases: boolean;
   *   hasUnmeasuredImages: boolean;
   *   imageBackingBytes: number;
   *   canvasBackingBytes: number;
   * }}
   */
  function measureHostWeight(host, rawPayloadBytes = 0) {
    const safeRaw =
      typeof rawPayloadBytes === "number" && Number.isFinite(rawPayloadBytes) && rawPayloadBytes > 0
        ? Math.floor(rawPayloadBytes)
        : 0;
    if (!host || typeof host.getElementsByTagName !== "function") {
      return {
        weight: { domNodes: 0, rawPayloadBytes: safeRaw, backingBytes: 0 },
        hasCanvases: false,
        hasUnmeasuredImages: false,
        imageBackingBytes: 0,
        canvasBackingBytes: 0,
      };
    }
    const all = host.getElementsByTagName("*");
    const domNodes = typeof all?.length === "number" ? all.length : 0;
    const imgInfo = measureImageBacking(host);
    const canvasInfo = measureCanvasBacking(host);
    return {
      weight: {
        domNodes,
        rawPayloadBytes: safeRaw,
        backingBytes: imgInfo.backingBytes + canvasInfo.backingBytes,
      },
      hasCanvases: canvasInfo.hasCanvases,
      hasUnmeasuredImages: imgInfo.hasUnmeasuredImages,
      imageBackingBytes: imgInfo.backingBytes,
      canvasBackingBytes: canvasInfo.backingBytes,
    };
  }

  /**
   * Estimate a surface host's composite memory weight: DOM node count, retained
   * raw payload bytes, and decoded image + canvas backing-store bytes.
   *
   * @param {Element | null | undefined} host
   * @param {number} [rawPayloadBytes]
   * @returns {SurfaceWeight}
   */
  function measureWeight(host, rawPayloadBytes = 0) {
    return measureHostWeight(host, rawPayloadBytes).weight;
  }

  /**
   * Clear all mirrored surface dataset attributes on `#preview-pane`.
   *
   * @param {HTMLElement | null} pane
   */
  function clearMirroredPaneAttrs(pane) {
    if (!pane?.dataset) {
      return;
    }
    for (const key of MIRRORED_PANE_KEYS) {
      delete pane.dataset[key];
    }
  }

  /**
   * Convert a `data-foo-bar` attribute name into its `dataset` camelCase key.
   *
   * @param {string} key
   * @returns {string}
   */
  function normalizeDatasetKey(key) {
    if (!key.startsWith("data-")) {
      return key;
    }
    return key.slice(5).replace(/-([a-z])/gu, (_match, ch) => ch.toUpperCase());
  }

  /**
   * @param {HTMLElement | null} pane
   * @param {Record<string, string | null>} paneAttrs
   * @param {string | null} previewOwner
   */
  function applyPaneAttrs(pane, paneAttrs, previewOwner) {
    if (!pane?.dataset) {
      return;
    }
    /** @type {Record<string, string | null>} */
    const normalized = {};
    for (const [rawKey, value] of Object.entries(paneAttrs)) {
      normalized[normalizeDatasetKey(rawKey)] = value;
    }
    for (const key of MIRRORED_PANE_KEYS) {
      const value = normalized[key];
      if (typeof value === "string") {
        pane.dataset[key] = value;
      } else {
        delete pane.dataset[key];
      }
    }
    for (const [key, value] of Object.entries(normalized)) {
      if (MIRRORED_PANE_KEYS.includes(key)) {
        continue;
      }
      if (typeof value === "string") {
        pane.dataset[key] = value;
      } else {
        delete pane.dataset[key];
      }
    }
    if (typeof previewOwner === "string") {
      pane.dataset.previewOwner = previewOwner;
    } else if (previewOwner === null && Object.hasOwn(normalized, "previewOwner")) {
      delete pane.dataset.previewOwner;
    }
  }

  /**
   * Remove unmanaged active hosts and direct non-stage placeholders inside `#preview-pane`
   * without disturbing suspended Tier 1 `.preview-surface-host` siblings.
   *
   * @param {HTMLElement | null} pane
   */
  function clearUnmanagedHosts(pane) {
    if (!pane?.children || typeof pane.children.length !== "number") {
      return;
    }
    const toRemove = [];
    for (let i = 0; i < pane.children.length; i += 1) {
      const child = /** @type {HTMLElement} */ (pane.children[i]);
      if (!child) {
        continue;
      }
      const isSurface = child.classList?.contains("preview-surface-host");
      if (isSurface && child.dataset?.surfaceState === "active" && !child.dataset?.surfaceKey) {
        toRemove.push(child);
      } else if (!isSurface && !child.classList?.contains("preview-file-stage")) {
        toRemove.push(child);
      }
    }
    for (const child of toRemove) {
      removeHost(child);
    }
  }

  /** @returns {string} */
  function fileSurfaceScope() {
    const pin = window.METABROWSER_SOURCE_PIN;
    if (pin && typeof pin === "object") {
      const rev = pin.pin || pin.ref || "";
      if (rev) {
        return `git:${rev}`;
      }
    }
    const tree = window.METABROWSER_TREE_SOURCE;
    if (tree && typeof tree === "object") {
      return `tree:${tree.oid || tree.href || ""}`;
    }
    return window.METABROWSER_SOURCE_KIND === "git_revision" ? "git" : "fs";
  }

  /** @param {string} path @returns {string} */
  function fileSurfaceKey(path) {
    return `file:${fileSurfaceScope()}:${path || ""}`;
  }

  /** @returns {"active" | "inert"} */
  function currentTrustMode() {
    return window.METABROWSER_SETTINGS?.CAPABILITIES?.active_content === true ? "active" : "inert";
  }

  /**
   * @param {string} kind
   * @param {string} [path]
   * @param {{ has(key: string): boolean } | null | undefined} [activeFiles]
   * @returns {boolean}
   */
  function isRetainableFile(kind, path, activeFiles) {
    if (!kind || !RETAINABLE_FILE_KINDS.has(kind)) {
      return false;
    }
    return !(typeof path === "string" && activeFiles?.has(path));
  }

  /**
   * Default retention policy when a caller does not pass an explicit `retainable` boolean.
   * File-tab kinds use the explicit `RETAINABLE_FILE_KINDS` allowlist.
   *
   * @param {SurfaceMainTabId} tab
   * @param {string} kind
   * @returns {boolean}
   */
  function defaultRetainable(tab, kind) {
    if (tab === "files") {
      return RETAINABLE_FILE_KINDS.has(kind);
    }
    return Boolean(kind) && kind !== "pdf" && kind !== "html" && kind !== "error";
  }

  /**
   * Remove direct non-surface placeholder children (`.loading`, `.preview-empty`,
   * `[data-preview-empty]`) when a real surface activates inside `#preview-pane`.
   *
   * @param {HTMLElement | null} pane
   */
  function clearPanePlaceholders(pane) {
    if (!pane?.children) {
      return;
    }
    const toRemove = [];
    for (let i = 0; i < pane.children.length; i += 1) {
      const child = /** @type {HTMLElement} */ (pane.children[i]);
      const isUnmanagedActiveHost =
        child?.classList?.contains("preview-surface-host") &&
        child.dataset?.surfaceState === "active" &&
        !child.dataset?.surfaceKey;
      if (
        isUnmanagedActiveHost ||
        (child &&
          !child.classList?.contains("preview-surface-host") &&
          (child.classList?.contains("loading") ||
            child.classList?.contains("preview-empty") ||
            child.dataset?.previewEmpty !== undefined))
      ) {
        toRemove.push(child);
      }
    }
    for (const child of toRemove) {
      removeHost(child);
    }
  }

  /**
   * @param {HTMLElement} host
   */
  function removeHost(host) {
    if (typeof host.remove === "function") {
      host.remove();
    } else if (host.parentElement && typeof host.parentElement.removeChild === "function") {
      host.parentElement.removeChild(host);
    }
  }

  /**
   * @param {HTMLElement} host
   * @param {"staged" | "active" | "suspended" | "detached"} state
   */
  function setHostState(host, state) {
    host.classList?.add("preview-surface-host");
    if (host.dataset) {
      delete host.dataset.surfaceDisposed;
    }
    if (state === "active") {
      host.classList?.remove("preview-file-stage");
      if (host.dataset) {
        host.dataset.surfaceState = "active";
        delete host.dataset.surfaceRetained;
      }
      host.inert = false;
      host.removeAttribute?.("aria-hidden");
      return;
    }
    if (state === "staged") {
      if (host.dataset) {
        host.dataset.surfaceState = "staged";
        delete host.dataset.surfaceRetained;
      }
      host.inert = true;
      host.setAttribute?.("aria-hidden", "true");
      return;
    }
    if (state === "suspended") {
      if (host.dataset) {
        host.dataset.surfaceState = "suspended";
        delete host.dataset.surfaceRetained;
      }
      host.inert = true;
      host.setAttribute?.("aria-hidden", "true");
      return;
    }
    // Tier 2 ("detached"): set `surfaceRetained` BEFORE detaching so any synchronous
    // MutationObserver or pruner sees it as retained rather than disposed.
    if (host.dataset) {
      host.dataset.surfaceState = "suspended";
      host.dataset.surfaceRetained = "true";
    }
    host.inert = true;
    host.setAttribute?.("aria-hidden", "true");
    removeHost(host);
  }

  /**
   * @param {Partial<SurfaceValidator> | undefined} input
   * @param {() => number} getThemeEpoch
   * @param {() => number} getFontEpoch
   * @returns {SurfaceValidator}
   */
  function normalizeValidator(input, getThemeEpoch, getFontEpoch) {
    const v = input ?? {};
    /** @type {Set<string>} */
    const dependentPaths =
      v.dependentPaths instanceof Set
        ? new Set(v.dependentPaths)
        : Array.isArray(v.dependentPaths)
          ? new Set(v.dependentPaths)
          : new Set();
    return {
      etag: v.etag ?? null,
      trustMode: v.trustMode === "inert" ? "inert" : "active",
      sourceScope: typeof v.sourceScope === "string" ? v.sourceScope : "",
      themeEpoch: typeof v.themeEpoch === "number" ? v.themeEpoch : getThemeEpoch(),
      fontEpoch: typeof v.fontEpoch === "number" ? v.fontEpoch : getFontEpoch(),
      headSha: v.headSha ?? null,
      recordRevision: v.recordRevision ?? null,
      historyGeneration: typeof v.historyGeneration === "number" ? v.historyGeneration : 0,
      dependentPaths,
      revalidateFile: v.revalidateFile === true,
      rerenderRequired: v.rerenderRequired === true,
    };
  }

  /**
   * Run disposer callbacks safely so one failure never skips remaining cleanup.
   *
   * @param {Array<() => void>} disposers
   * @param {(error: unknown) => void} onError
   */
  function runDisposers(disposers, onError) {
    const snapshot = disposers.splice(0, disposers.length);
    for (const dispose of snapshot) {
      if (typeof dispose !== "function") {
        continue;
      }
      try {
        dispose();
      } catch (error) {
        onError(error);
      }
    }
  }

  /**
   * Create a bounded surface retention store instance.
   *
   * @param {MetabrowserSurfaceStoreOptions} [options]
   * @returns {MetabrowserSurfaceStore}
   */
  function create(options = {}) {
    /** @type {Map<string, SurfaceEntry>} */
    const surfaces = new Map();
    /** @type {Map<SurfaceMainTabId, string>} */
    const tabPinned = new Map();
    /**
     * Per-entry cached weight metadata so `suspendEntry()` avoids re-walking
     * static DOM trees on every navigation.
     *
     * @type {WeakMap<SurfaceEntry, {
     *   hasCanvases: boolean;
     *   hasUnmeasuredImages: boolean;
     *   imageBackingBytes: number;
     *   canvasBackingBytes: number;
     * }>}
     */
    const weightCache = new WeakMap();
    /**
     * Metadata updates recorded via `updateEntryMeta()` while a surface is still staged.
     *
     * @type {WeakMap<SurfaceStage, {
     *   dependentPaths: Set<string>;
     *   rawPayloadBytes: number | null;
     *   deltaRawPayloadBytes: number;
     * }>}
     */
    const stageMeta = new WeakMap();
    /** @type {SurfaceEntry | null} */
    let activeEntry = null;
    /** @type {SurfaceStage | null} */
    let pendingStage = null;
    /** Maximum number of `lifecycle.trim()` passes per entry to guard against buggy hooks. */
    const MAX_TRIM_ITERATIONS = 8;
    let enforcingBudgets = false;
    let seq = 0;
    let bfcacheSuspended = false;
    /** @type {string | null} */
    let bfcacheSuspendedKey = null;

    /** @type {HTMLElement | null} */
    let pane = options.pane ?? null;
    /** @type {MetabrowserSurfaceStoreOptions["previewPane"] | null} */
    let previewPane = options.previewPane ?? null;
    /** @type {((entry: SurfaceEntry) => void) | null} */
    let onActivated = options.onActivated ?? null;
    /** @type {(() => void) | null} */
    let onSyncPane = options.onSyncPane ?? null;
    /** @type {(error: unknown) => void} */
    let onDisposeError =
      options.onDisposeError ??
      ((error) => {
        console.error("metabrowser: surface dispose error", error);
      });
    let preferDetachedAll = options.preferDetachedAll === true;
    /** @type {() => number} */
    let getThemeEpoch =
      options.getThemeEpoch ??
      (() =>
        typeof window.__metabrowserThemeEpoch === "number" ? window.__metabrowserThemeEpoch : 0);
    /** @type {() => number} */
    let getFontEpoch =
      options.getFontEpoch ??
      (() =>
        typeof window.__metabrowserFontEpoch === "number" ? window.__metabrowserFontEpoch : 0);
    /** @type {() => Document} */
    let getDocument = options.getDocument ?? (() => document);
    /** @type {SurfaceStoreBudgets} */
    let budgets = { ...DEFAULT_BUDGETS, ...(options.budgets ?? {}) };

    /** @returns {HTMLElement | null} */
    function resolvePane() {
      if (pane) {
        return pane;
      }
      const doc = getDocument();
      return doc && typeof doc.getElementById === "function"
        ? doc.getElementById("preview-pane")
        : null;
    }

    /**
     * @param {SurfaceEntry} entry
     * @returns {boolean}
     */
    function isPinned(entry) {
      return tabPinned.get(entry.tab) === entry.key;
    }

    /**
     * Order eviction/demotion candidates: unpinned LRU first, then pinned LRU.
     *
     * @param {SurfaceEntry} a
     * @param {SurfaceEntry} b
     * @returns {number}
     */
    function compareEvictionPriority(a, b) {
      const aPinned = isPinned(a) ? 1 : 0;
      const bPinned = isPinned(b) ? 1 : 0;
      if (aPinned !== bPinned) {
        return aPinned - bPinned;
      }
      return a.lastUsedSeq - b.lastUsedSeq;
    }

    /**
     * Measure and cache full weight for `entry` (called on adopt, commit, or
     * when `entry.weightDirty` is set).
     *
     * @param {SurfaceEntry} entry
     * @param {number} [rawPayloadBytes]
     */
    function refreshEntryWeightFull(entry, rawPayloadBytes) {
      const raw = rawPayloadBytes ?? entry.weight?.rawPayloadBytes ?? 0;
      const measured = measureHostWeight(entry.host, raw);
      entry.weight = measured.weight;
      entry.weightDirty = false;
      weightCache.set(entry, {
        hasCanvases: measured.hasCanvases,
        hasUnmeasuredImages: measured.hasUnmeasuredImages,
        imageBackingBytes: measured.imageBackingBytes,
        canvasBackingBytes: measured.canvasBackingBytes,
      });
    }

    /**
     * Incrementally refresh `entry.weight` on suspend without re-walking static
     * DOM trees: only re-walks the full tree if `entry.weightDirty` is set, and
     * otherwise only scans `<canvas>` when canvases are present (e.g. treemap
     * `zeroCanvas()`) or `<img>` when images were still decoding at commit time.
     *
     * @param {SurfaceEntry} entry
     */
    function refreshEntryWeightOnSuspend(entry) {
      const cached = weightCache.get(entry);
      if (entry.weightDirty || !cached) {
        refreshEntryWeightFull(entry, entry.weight.rawPayloadBytes);
        return;
      }
      if (!cached.hasCanvases && !cached.hasUnmeasuredImages) {
        return;
      }
      if (!entry.host || typeof entry.host.getElementsByTagName !== "function") {
        return;
      }
      if (cached.hasUnmeasuredImages) {
        const imgInfo = measureImageBacking(entry.host);
        cached.imageBackingBytes = imgInfo.backingBytes;
        cached.hasUnmeasuredImages = imgInfo.hasUnmeasuredImages;
      }
      if (cached.hasCanvases) {
        const canvasInfo = measureCanvasBacking(entry.host);
        cached.canvasBackingBytes = canvasInfo.backingBytes;
        cached.hasCanvases = canvasInfo.hasCanvases;
      }
      entry.weight = {
        domNodes: entry.weight.domNodes,
        rawPayloadBytes: entry.weight.rawPayloadBytes,
        backingBytes: cached.imageBackingBytes + cached.canvasBackingBytes,
      };
    }

    /**
     * Dispose a surface entry at most once. Re-entrancy safe.
     *
     * @param {SurfaceEntry} entry
     */
    function disposeEntry(entry) {
      if (entry.disposed) {
        return;
      }
      const wasActive = activeEntry === entry;
      entry.disposed = true;
      if (surfaces.get(entry.key) === entry) {
        surfaces.delete(entry.key);
      }
      if (tabPinned.get(entry.tab) === entry.key) {
        tabPinned.delete(entry.tab);
      }
      if (wasActive) {
        activeEntry = null;
      }
      if (bfcacheSuspendedKey === entry.key) {
        bfcacheSuspended = false;
        bfcacheSuspendedKey = null;
      }
      if (entry.host.dataset) {
        delete entry.host.dataset.surfaceRetained;
        entry.host.dataset.surfaceDisposed = "true";
      }
      try {
        if (typeof entry.lifecycle.dispose === "function") {
          try {
            entry.lifecycle.dispose();
          } catch (error) {
            onDisposeError(error);
          }
        }
        runDisposers(entry.disposers, onDisposeError);
      } finally {
        removeHost(entry.host);
        if (wasActive) {
          clearMirroredPaneAttrs(resolvePane());
        }
      }
    }

    /**
     * Dispose a staged host at most once.
     *
     * @param {SurfaceStage} stage
     * @returns {boolean}
     */
    function disposeStage(stage) {
      if (stage.cancelled || stage.committed) {
        return false;
      }
      stage.cancelled = true;
      if (pendingStage === stage) {
        pendingStage = null;
      }
      if (stage.host.dataset) {
        delete stage.host.dataset.surfaceRetained;
        stage.host.dataset.surfaceDisposed = "true";
      }
      try {
        runDisposers(stage.disposers, onDisposeError);
      } finally {
        removeHost(stage.host);
      }
      return true;
    }

    /**
     * Demote a Tier 1 connected-hidden surface to Tier 2 detached.
     *
     * @param {SurfaceEntry} entry
     */
    function demoteToDetached(entry) {
      if (entry.disposed || entry === activeEntry) {
        return;
      }
      entry.tier = "detached";
      setHostState(entry.host, "detached");
    }

    /**
     * True when `entry` exceeds any single-surface retention ceiling.
     *
     * @param {SurfaceEntry} entry
     * @returns {boolean}
     */
    function exceedsSingleSurfaceCaps(entry) {
      return (
        entry.weight.domNodes > budgets.maxSingleSurfaceDomNodes ||
        entry.weight.rawPayloadBytes > budgets.maxSingleSurfaceRawBytes ||
        entry.weight.backingBytes > budgets.maxRetainedBackingBytes
      );
    }

    /**
     * Invoke `entry.lifecycle.trim()` up to `MAX_TRIM_ITERATIONS` while `shouldContinue()`
     * holds, refreshing cached composite weight after each trim pass.
     *
     * @param {SurfaceEntry} entry
     * @param {() => boolean} shouldContinue
     * @param {(prevWeight: SurfaceWeight) => void} [onWeightDelta]
     */
    function runBoundedTrim(entry, shouldContinue, onWeightDelta) {
      if (typeof entry.lifecycle.trim !== "function") {
        return;
      }
      for (let i = 0; i < MAX_TRIM_ITERATIONS; i += 1) {
        if (entry.disposed || !shouldContinue()) {
          break;
        }
        const prevWeight = { ...entry.weight };
        let trimmed = false;
        try {
          trimmed = entry.lifecycle.trim() === true;
        } catch (error) {
          onDisposeError(error);
          break;
        }
        if (entry.disposed) {
          onWeightDelta?.(prevWeight);
          break;
        }
        refreshEntryWeightFull(entry, entry.weight.rawPayloadBytes);
        onWeightDelta?.(prevWeight);
        if (!trimmed) {
          break;
        }
      }
    }

    function enforceBudgets() {
      if (enforcingBudgets) {
        return;
      }
      enforcingBudgets = true;
      try {
        // Step 1: Tier 1 (connected-hidden) ceilings -> demote to Tier 2.
        /** @type {SurfaceEntry[]} */
        const connected = [];
        let connectedDomNodes = 0;
        for (const entry of surfaces.values()) {
          if (!entry.disposed && entry !== activeEntry && entry.tier === "connected-hidden") {
            connected.push(entry);
            connectedDomNodes += entry.weight.domNodes;
          }
        }
        if (
          connected.length > budgets.maxConnectedSurfaces ||
          connectedDomNodes > budgets.maxConnectedDomNodes
        ) {
          connected.sort(compareEvictionPriority);
          let connectedCount = connected.length;
          for (const candidate of connected) {
            if (
              connectedCount <= budgets.maxConnectedSurfaces &&
              connectedDomNodes <= budgets.maxConnectedDomNodes
            ) {
              break;
            }
            demoteToDetached(candidate);
            connectedCount -= 1;
            connectedDomNodes -= candidate.weight.domNodes;
          }
        }

        // Step 2: Total retained composite caps -> evict count overflow, trim heavy
        // inactive sub-tabs first on weight overflow, then evict remaining overflow.
        let totalSurfaces = 0;
        let totalDomNodes = 0;
        let totalRawBytes = 0;
        let totalBackingBytes = 0;
        /** @type {SurfaceEntry[]} */
        const candidates = [];
        for (const entry of surfaces.values()) {
          if (entry.disposed) {
            continue;
          }
          totalSurfaces += 1;
          totalDomNodes += entry.weight.domNodes;
          totalRawBytes += entry.weight.rawPayloadBytes;
          totalBackingBytes += entry.weight.backingBytes;
          if (entry !== activeEntry) {
            candidates.push(entry);
          }
        }
        const overWeight = () =>
          totalDomNodes > budgets.maxRetainedDomNodes ||
          totalRawBytes > budgets.maxRetainedRawBytes ||
          totalBackingBytes > budgets.maxRetainedBackingBytes;
        if (totalSurfaces <= budgets.maxRetainedSurfaces && !overWeight()) {
          return;
        }
        candidates.sort(compareEvictionPriority);

        // Step 2a: Surface-count cap can only be satisfied by disposing oldest candidates.
        for (const candidate of candidates) {
          if (totalSurfaces <= budgets.maxRetainedSurfaces) {
            break;
          }
          if (candidate.disposed) {
            continue;
          }
          totalSurfaces -= 1;
          totalDomNodes -= candidate.weight.domNodes;
          totalRawBytes -= candidate.weight.rawPayloadBytes;
          totalBackingBytes -= candidate.weight.backingBytes;
          disposeEntry(candidate);
        }
        if (!overWeight()) {
          return;
        }

        // Step 2b: Ask suspended candidates to trim heavy inactive sub-state (e.g. PR/Stack
        // diff sub-tabs) before disposing the whole surface.
        for (const candidate of candidates) {
          if (!overWeight()) {
            break;
          }
          if (candidate.disposed) {
            continue;
          }
          runBoundedTrim(candidate, overWeight, (prev) => {
            if (candidate.disposed) {
              totalSurfaces -= 1;
              totalDomNodes -= prev.domNodes;
              totalRawBytes -= prev.rawPayloadBytes;
              totalBackingBytes -= prev.backingBytes;
            } else {
              totalDomNodes += candidate.weight.domNodes - prev.domNodes;
              totalRawBytes += candidate.weight.rawPayloadBytes - prev.rawPayloadBytes;
              totalBackingBytes += candidate.weight.backingBytes - prev.backingBytes;
            }
          });
        }
        if (!overWeight()) {
          return;
        }

        // Step 2c: Evict remaining candidates if aggregate weight is still over cap.
        for (const candidate of candidates) {
          if (!overWeight()) {
            break;
          }
          if (candidate.disposed) {
            continue;
          }
          totalSurfaces -= 1;
          totalDomNodes -= candidate.weight.domNodes;
          totalRawBytes -= candidate.weight.rawPayloadBytes;
          totalBackingBytes -= candidate.weight.backingBytes;
          disposeEntry(candidate);
        }
      } finally {
        enforcingBudgets = false;
      }
    }

    /**
     * Suspend `entry` (or dispose it if non-retainable, if `suspend()` throws,
     * or if its post-suspend weight still exceeds single-surface ceilings after trim).
     *
     * @param {SurfaceEntry} entry
     * @param {string} [reason]
     */
    function suspendEntry(entry, reason) {
      if (entry.disposed) {
        return;
      }
      const currentPane = resolvePane();
      if (entry === activeEntry && currentPane && typeof currentPane.scrollTop === "number") {
        entry.scrollTop = currentPane.scrollTop;
      }
      if (activeEntry === entry) {
        activeEntry = null;
      }
      if (!entry.retainable) {
        disposeEntry(entry);
        return;
      }
      if (!entry.lifecycleSuspended) {
        entry.lifecycleSuspended = true;
        if (typeof entry.lifecycle.suspend === "function") {
          try {
            entry.lifecycle.suspend(reason);
          } catch (error) {
            onDisposeError(error);
            entry.retainable = false;
            disposeEntry(entry);
            return;
          }
        }
      }
      if (entry.disposed) {
        return;
      }
      // Refresh cached weight after suspend() without re-walking unchanged static trees
      // (while still capturing zeroCanvas() on canvas surfaces and dirty-tree updates).
      refreshEntryWeightOnSuspend(entry);
      if (exceedsSingleSurfaceCaps(entry)) {
        runBoundedTrim(entry, () => exceedsSingleSurfaceCaps(entry));
      }
      if (entry.disposed) {
        return;
      }
      if (exceedsSingleSurfaceCaps(entry)) {
        entry.retainable = false;
        disposeEntry(entry);
        return;
      }
      if (
        preferDetachedAll ||
        entry.preferDetached ||
        budgets.maxConnectedSurfaces <= 0 ||
        entry.weight.domNodes > budgets.maxConnectedDomNodes
      ) {
        entry.tier = "detached";
        setHostState(entry.host, "detached");
      } else {
        entry.tier = "connected-hidden";
        setHostState(entry.host, "suspended");
      }
      enforceBudgets();
    }

    /** @type {MetabrowserSurfaceStore["cancelStage"]} */
    function cancelStage(stage) {
      const target = stage ?? pendingStage;
      if (!target) {
        return false;
      }
      return disposeStage(target);
    }

    /** @type {MetabrowserSurfaceStore["adopt"]} */
    function adopt(pending) {
      if (!pending?.host || typeof pending.key !== "string" || !pending.key) {
        return null;
      }
      cancelStage();
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;

      if (activeEntry && activeEntry.host !== pending.host) {
        suspendEntry(activeEntry, "adopt");
      }
      const existing = surfaces.get(pending.key);
      if (existing && existing.host !== pending.host) {
        disposeEntry(existing);
      }

      const currentPane = resolvePane();
      if (pending.host.dataset) {
        pending.host.dataset.surfaceKey = pending.key;
      }
      if (currentPane && pending.host.parentElement !== currentPane) {
        currentPane.appendChild(pending.host);
      }
      clearPanePlaceholders(currentPane);
      setHostState(pending.host, "active");

      const retainable =
        typeof pending.retainable === "boolean"
          ? pending.retainable
          : defaultRetainable(pending.tab, pending.kind);
      const preferDetached =
        typeof pending.preferDetached === "boolean"
          ? pending.preferDetached
          : PREFER_DETACHED_KINDS.has(pending.kind);

      const measured = measureHostWeight(pending.host, pending.rawPayloadBytes ?? 0);
      seq += 1;
      /** @type {SurfaceEntry} */
      const entry = {
        key: pending.key,
        tab: pending.tab,
        kind: pending.kind,
        retainable,
        preferDetached,
        host: pending.host,
        scrollTop: 0,
        activeViewId: pending.activeViewId ?? null,
        validator: normalizeValidator(pending.validator, getThemeEpoch, getFontEpoch),
        weight: measured.weight,
        weightDirty: false,
        tier: "active",
        disposers: Array.isArray(pending.disposers) ? [...pending.disposers] : [],
        lifecycle: pending.lifecycle ?? {},
        lifecycleSuspended: false,
        paneAttrs: pending.paneAttrs ? { ...pending.paneAttrs } : {},
        previewOwner: pending.previewOwner ?? null,
        disposed: false,
        lastUsedSeq: seq,
      };
      weightCache.set(entry, {
        hasCanvases: measured.hasCanvases,
        hasUnmeasuredImages: measured.hasUnmeasuredImages,
        imageBackingBytes: measured.imageBackingBytes,
        canvasBackingBytes: measured.canvasBackingBytes,
      });

      surfaces.set(entry.key, entry);
      activeEntry = entry;
      tabPinned.set(entry.tab, entry.key);
      if (pending.paneAttrs || pending.previewOwner !== undefined) {
        applyPaneAttrs(currentPane, entry.paneAttrs, entry.previewOwner);
      }
      enforceBudgets();
      onSyncPane?.();
      if (onActivated) {
        onActivated(entry);
      } else {
        window.MetabrowserPageLabels?.surfaceActivated?.(entry.host);
      }
      return entry;
    }

    /** @type {MetabrowserSurfaceStore["acquire"]} */
    function acquire(key) {
      const entry = surfaces.get(key);
      return entry && !entry.disposed ? entry : null;
    }

    /** @type {MetabrowserSurfaceStore["isStageCurrent"]} */
    function isStageCurrent(host) {
      if (
        !host ||
        !pendingStage ||
        pendingStage.cancelled ||
        pendingStage.committed ||
        pendingStage.host !== host
      ) {
        return false;
      }
      if (previewPane && !previewPane.isCurrent(pendingStage.claim)) {
        return false;
      }
      return true;
    }

    /** @type {MetabrowserSurfaceStore["stage"]} */
    function stage(spec) {
      cancelStage();
      const doc = getDocument();
      const host = spec.host ?? doc.createElement("div");
      if (host.dataset) {
        host.dataset.surfaceKey = spec.key;
      }
      setHostState(host, "staged");
      const currentPane = resolvePane();
      if (currentPane && host.parentElement !== currentPane) {
        currentPane.appendChild(host);
      }

      const retainable =
        typeof spec.retainable === "boolean"
          ? spec.retainable
          : defaultRetainable(spec.tab, spec.kind);
      const preferDetached =
        typeof spec.preferDetached === "boolean"
          ? spec.preferDetached
          : PREFER_DETACHED_KINDS.has(spec.kind);

      /** @type {SurfaceStage} */
      const nextStage = {
        key: spec.key,
        tab: spec.tab,
        kind: spec.kind,
        claim: spec.claim,
        retainable,
        preferDetached,
        host,
        disposers: [],
        cancelled: false,
        committed: false,
      };
      pendingStage = nextStage;
      return nextStage;
    }

    /** @type {MetabrowserSurfaceStore["commit"]} */
    function commit(targetStage, meta = {}) {
      if (
        !targetStage ||
        targetStage.cancelled ||
        targetStage.committed ||
        pendingStage !== targetStage
      ) {
        if (targetStage && !targetStage.cancelled && !targetStage.committed) {
          disposeStage(targetStage);
        }
        return null;
      }
      if (previewPane && !previewPane.isCurrent(targetStage.claim)) {
        disposeStage(targetStage);
        return null;
      }

      pendingStage = null;
      targetStage.committed = true;
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;

      if (activeEntry) {
        if (activeEntry.key === targetStage.key) {
          disposeEntry(activeEntry);
        } else {
          suspendEntry(activeEntry, "commit");
        }
      }
      const staleSameKey = surfaces.get(targetStage.key);
      if (staleSameKey) {
        disposeEntry(staleSameKey);
      }

      const currentPane = resolvePane();
      if (currentPane && targetStage.host.parentElement !== currentPane) {
        currentPane.appendChild(targetStage.host);
      }
      clearPanePlaceholders(currentPane);
      setHostState(targetStage.host, "active");

      const stageDisposers = targetStage.disposers.splice(0, targetStage.disposers.length);
      const metaDisposers = Array.isArray(meta.disposers) ? meta.disposers : [];
      const retainable =
        typeof meta.retainable === "boolean" ? meta.retainable : targetStage.retainable;
      const preferDetached =
        typeof meta.preferDetached === "boolean" ? meta.preferDetached : targetStage.preferDetached;
      const extra = stageMeta.get(targetStage);
      const validator = normalizeValidator(meta.validator, getThemeEpoch, getFontEpoch);
      if (extra) {
        if (!validator.dependentPaths) {
          validator.dependentPaths = new Set();
        }
        for (const dep of extra.dependentPaths) {
          validator.dependentPaths.add(dep);
        }
      }
      const baseRawBytes =
        extra && extra.rawPayloadBytes !== null
          ? extra.rawPayloadBytes
          : (meta.rawPayloadBytes ?? 0);
      const effectiveRawBytes = Math.max(0, baseRawBytes + (extra?.deltaRawPayloadBytes ?? 0));
      const measured = measureHostWeight(targetStage.host, effectiveRawBytes);

      seq += 1;
      /** @type {SurfaceEntry} */
      const entry = {
        key: targetStage.key,
        tab: targetStage.tab,
        kind: targetStage.kind,
        retainable,
        preferDetached,
        host: targetStage.host,
        scrollTop: 0,
        activeViewId: meta.activeViewId ?? null,
        validator,
        weight: measured.weight,
        weightDirty: false,
        tier: "active",
        disposers: [...stageDisposers, ...metaDisposers],
        lifecycle: meta.lifecycle ?? {},
        lifecycleSuspended: false,
        paneAttrs: meta.paneAttrs ? { ...meta.paneAttrs } : {},
        previewOwner: meta.previewOwner ?? null,
        disposed: false,
        lastUsedSeq: seq,
      };
      weightCache.set(entry, {
        hasCanvases: measured.hasCanvases,
        hasUnmeasuredImages: measured.hasUnmeasuredImages,
        imageBackingBytes: measured.imageBackingBytes,
        canvasBackingBytes: measured.canvasBackingBytes,
      });

      surfaces.set(entry.key, entry);
      activeEntry = entry;
      tabPinned.set(entry.tab, entry.key);

      applyPaneAttrs(currentPane, entry.paneAttrs, entry.previewOwner);
      if (previewPane) {
        previewPane.settle(targetStage.claim, "content");
      }
      enforceBudgets();
      onSyncPane?.();
      onActivated?.(entry);
      return entry;
    }

    /** @type {MetabrowserSurfaceStore["resume"]} */
    function resume(key, resumeOptions) {
      const claim = resumeOptions.claim;
      if (previewPane && !previewPane.isCurrent(claim)) {
        return null;
      }
      const entry = surfaces.get(key);
      if (!entry || entry.disposed) {
        return null;
      }

      cancelStage();

      const currentPane = resolvePane();
      // Same-entry resume is an idempotent no-op for scrollTop & lifecycle.resume():
      // never overwrite live scrollTop with stale entry.scrollTop or double-resume.
      if (activeEntry === entry) {
        if (currentPane && entry.host.parentElement !== currentPane) {
          currentPane.appendChild(entry.host);
        }
        clearPanePlaceholders(currentPane);
        setHostState(entry.host, "active");

        seq += 1;
        entry.tier = "active";
        entry.lastUsedSeq = seq;
        tabPinned.set(entry.tab, entry.key);

        if (resumeOptions.paneAttrs) {
          entry.paneAttrs = { ...entry.paneAttrs, ...resumeOptions.paneAttrs };
        }
        if (resumeOptions.previewOwner !== undefined) {
          entry.previewOwner = resumeOptions.previewOwner;
        }
        applyPaneAttrs(currentPane, entry.paneAttrs, entry.previewOwner);

        resumeOptions.onBeforeResume?.();
        if (entry.disposed || (previewPane && !previewPane.isCurrent(claim))) {
          return null;
        }

        if (entry.lifecycleSuspended) {
          bfcacheSuspended = false;
          bfcacheSuspendedKey = null;
          const currentThemeEpoch = getThemeEpoch();
          const currentFontEpoch = getFontEpoch();
          const themeEpochChanged = entry.validator.themeEpoch !== currentThemeEpoch;
          const fontEpochChanged = entry.validator.fontEpoch !== currentFontEpoch;
          entry.validator.themeEpoch = currentThemeEpoch;
          entry.validator.fontEpoch = currentFontEpoch;
          entry.lifecycleSuspended = false;
          if (typeof entry.lifecycle.resume === "function") {
            try {
              entry.lifecycle.resume({
                ...(resumeOptions.routeContext ?? {}),
                themeEpochChanged,
                fontEpochChanged,
                themeEpoch: currentThemeEpoch,
                fontEpoch: currentFontEpoch,
              });
            } catch (error) {
              onDisposeError(error);
              disposeEntry(entry);
              clearMirroredPaneAttrs(currentPane);
              if (currentPane?.dataset) {
                delete currentPane.dataset.previewOwner;
              }
              if (currentPane && typeof currentPane.scrollTop === "number") {
                currentPane.scrollTop = 0;
              }
              return null;
            }
          }
          if (entry.disposed) {
            clearMirroredPaneAttrs(currentPane);
            if (currentPane?.dataset) {
              delete currentPane.dataset.previewOwner;
            }
            if (currentPane && typeof currentPane.scrollTop === "number") {
              currentPane.scrollTop = 0;
            }
            return null;
          }
        }

        if (previewPane && resumeOptions.settleOutcome !== false) {
          previewPane.settle(claim, "content");
        }
        enforceBudgets();
        onSyncPane?.();
        onActivated?.(entry);
        return entry;
      }

      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;

      // Snapshot and suspend outgoing activeEntry BEFORE invoking onBeforeResume so
      // outgoing scrollTop is captured before callers mutate pane state or URL.
      if (activeEntry) {
        suspendEntry(activeEntry, "resume");
      }
      if (entry.disposed) {
        return null;
      }

      resumeOptions.onBeforeResume?.();
      if (entry.disposed || (previewPane && !previewPane.isCurrent(claim))) {
        return null;
      }

      if (currentPane && entry.host.parentElement !== currentPane) {
        currentPane.appendChild(entry.host);
      }
      clearPanePlaceholders(currentPane);
      setHostState(entry.host, "active");

      seq += 1;
      entry.tier = "active";
      entry.lastUsedSeq = seq;
      activeEntry = entry;
      tabPinned.set(entry.tab, entry.key);

      if (resumeOptions.paneAttrs) {
        entry.paneAttrs = { ...entry.paneAttrs, ...resumeOptions.paneAttrs };
      }
      if (resumeOptions.previewOwner !== undefined) {
        entry.previewOwner = resumeOptions.previewOwner;
      }
      applyPaneAttrs(currentPane, entry.paneAttrs, entry.previewOwner);

      // Restore scrollTop BEFORE lifecycle.resume() so scroll-spy / TOC hooks see
      // the restored scroll position rather than 0.
      const shouldRestoreScroll =
        resumeOptions.suppressScrollRestore !== true && resumeOptions.restoreScroll !== false;
      if (currentPane && shouldRestoreScroll) {
        currentPane.scrollTop =
          typeof resumeOptions.scrollTop === "number" ? resumeOptions.scrollTop : entry.scrollTop;
      }

      const currentThemeEpoch = getThemeEpoch();
      const currentFontEpoch = getFontEpoch();
      const themeEpochChanged = entry.validator.themeEpoch !== currentThemeEpoch;
      const fontEpochChanged = entry.validator.fontEpoch !== currentFontEpoch;
      entry.validator.themeEpoch = currentThemeEpoch;
      entry.validator.fontEpoch = currentFontEpoch;
      entry.lifecycleSuspended = false;

      if (typeof entry.lifecycle.resume === "function") {
        try {
          entry.lifecycle.resume({
            ...(resumeOptions.routeContext ?? {}),
            themeEpochChanged,
            fontEpochChanged,
            themeEpoch: currentThemeEpoch,
            fontEpoch: currentFontEpoch,
          });
        } catch (error) {
          onDisposeError(error);
          disposeEntry(entry);
          clearMirroredPaneAttrs(currentPane);
          if (currentPane?.dataset) {
            delete currentPane.dataset.previewOwner;
          }
          if (currentPane && typeof currentPane.scrollTop === "number") {
            currentPane.scrollTop = 0;
          }
          return null;
        }
      }
      if (entry.disposed) {
        clearMirroredPaneAttrs(currentPane);
        if (currentPane?.dataset) {
          delete currentPane.dataset.previewOwner;
        }
        if (currentPane && typeof currentPane.scrollTop === "number") {
          currentPane.scrollTop = 0;
        }
        return null;
      }

      // Settle previewPane ONLY after lifecycle.resume() succeeded cleanly.
      if (previewPane && resumeOptions.settleOutcome !== false) {
        previewPane.settle(claim, "content");
      }

      enforceBudgets();
      onSyncPane?.();
      onActivated?.(entry);
      return entry;
    }

    /** @type {MetabrowserSurfaceStore["suspendActive"]} */
    function suspendActive(reason = "suspend") {
      cancelStage();
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;
      if (activeEntry) {
        suspendEntry(activeEntry, reason);
      }
      clearMirroredPaneAttrs(resolvePane());
    }

    /** @type {MetabrowserSurfaceStore["markDirty"]} */
    function markDirty(keyOrPredicate, flags = { revalidateFile: true, rerenderRequired: true }) {
      let count = 0;
      /** @param {SurfaceEntry} entry */
      function applyFlags(entry) {
        if (entry.disposed) {
          return;
        }
        if (typeof flags.revalidateFile === "boolean") {
          entry.validator.revalidateFile = flags.revalidateFile;
        }
        if (typeof flags.rerenderRequired === "boolean") {
          entry.validator.rerenderRequired = flags.rerenderRequired;
        }
        count += 1;
      }

      if (typeof keyOrPredicate === "string") {
        const entry = surfaces.get(keyOrPredicate);
        if (entry) {
          applyFlags(entry);
        }
        return count;
      }
      for (const entry of Array.from(surfaces.values())) {
        if (!entry.disposed && keyOrPredicate(entry)) {
          applyFlags(entry);
        }
      }
      return count;
    }

    /** @type {MetabrowserSurfaceStore["markFilesDirty"]} */
    function markFilesDirty(paths) {
      /** @type {Set<string>} */
      const changed = new Set();
      for (const raw of paths) {
        if (typeof raw === "string") {
          changed.add(raw.endsWith("/") ? raw.slice(0, -1) : raw);
        }
      }
      if (changed.size === 0) {
        return 0;
      }
      let count = 0;
      for (const entry of Array.from(surfaces.values())) {
        if (entry.disposed || entry.tab !== "files") {
          continue;
        }
        const entryPath = entry.host.dataset?.renderedPath ?? entry.paneAttrs.renderedPath ?? "";
        let directHit = false;
        let ancestor = entryPath;
        while (true) {
          if (changed.has(ancestor)) {
            directHit = true;
            break;
          }
          if (!ancestor) {
            break;
          }
          ancestor = ancestor.includes("/") ? ancestor.slice(0, ancestor.lastIndexOf("/")) : "";
        }
        let folderHit = false;
        if (entry.kind === "folder") {
          const prefix = entryPath ? `${entryPath}/` : "";
          for (const p of changed) {
            if (!entryPath || p === entryPath || p.startsWith(prefix)) {
              folderHit = true;
              break;
            }
          }
        }
        let depHit = false;
        const deps = entry.validator.dependentPaths;
        if (deps && deps.size > 0) {
          for (const p of changed) {
            if (!p || deps.has(p)) {
              depHit = true;
              break;
            }
            const dirPrefix = `${p}/`;
            for (const dep of deps) {
              const normalizedDep = dep.endsWith("/") ? dep.slice(0, -1) : dep;
              if (normalizedDep === p || normalizedDep.startsWith(dirPrefix)) {
                depHit = true;
                break;
              }
            }
            if (depHit) {
              break;
            }
          }
        }
        if (depHit || folderHit) {
          entry.validator.revalidateFile = true;
          entry.validator.rerenderRequired = true;
          count += 1;
        } else if (directHit) {
          entry.validator.revalidateFile = true;
          count += 1;
        }
      }
      return count;
    }

    /** @type {MetabrowserSurfaceStore["markAllFilesDirty"]} */
    function markAllFilesDirty(options = {}) {
      const foldersOnly = options.foldersOnly === true;
      return markDirty(
        (entry) => entry.tab === "files" && (!foldersOnly || entry.kind === "folder"),
        { revalidateFile: true, rerenderRequired: true },
      );
    }

    /** @type {MetabrowserSurfaceStore["handleCacheCleared"]} */
    function handleCacheCleared(detail) {
      if (Array.isArray(detail?.paths)) {
        return markFilesDirty(detail.paths);
      }
      if (typeof detail?.path === "string" && detail.path) {
        return markFilesDirty([detail.path]);
      }
      return markAllFilesDirty();
    }

    /** @type {MetabrowserSurfaceStore["clearHomePins"]} */
    function clearHomePins() {
      clearPins();
      const rootKey = fileSurfaceKey("");
      /** @param {SurfaceEntry} entry */
      const isHomeEntry = (entry) =>
        entry.key === rootKey || entry.key === "pulls:list" || entry.key === "issues:list";
      if (activeEntry && isHomeEntry(activeEntry)) {
        // Keep the active home surface visible until its replacement commits so going home
        // never flashes a blank pane, while forcing a fresh render rather than resuming it.
        activeEntry.validator.revalidateFile = true;
        activeEntry.validator.rerenderRequired = true;
      }
      evict((entry) => entry !== activeEntry && isHomeEntry(entry));
    }

    /** @type {MetabrowserSurfaceStore["evictFile"]} */
    function evictFile(path) {
      if (typeof path === "string" && path.length > 0) {
        return evict(
          (entry) =>
            entry.tab === "files" &&
            (entry.host.dataset?.renderedPath === path || entry.paneAttrs?.renderedPath === path),
        );
      }
      return evict((entry) => entry.tab === "files");
    }

    /** @type {MetabrowserSurfaceStore["mountUnmanaged"]} */
    function mountUnmanaged(targetPane, content, reason = "handoff") {
      suspendActive(reason);
      clearMirroredPaneAttrs(targetPane);
      if (!targetPane.children || typeof targetPane.appendChild !== "function") {
        if (typeof content === "string") {
          targetPane.innerHTML = content;
        } else {
          targetPane.replaceChildren?.(content);
        }
        return targetPane;
      }
      clearUnmanagedHosts(targetPane);
      const doc = getDocument();
      const host = doc.createElement("div");
      host.className = "preview-surface-host";
      host.dataset.surfaceState = "active";
      if (typeof content === "string") {
        host.innerHTML = content;
      } else {
        host.appendChild(content);
      }
      targetPane.appendChild(host);
      return host;
    }

    /** @type {MetabrowserSurfaceStore["acquireValidFile"]} */
    function acquireValidFile(path) {
      const scope = fileSurfaceScope();
      const trustMode = currentTrustMode();
      evict(
        (entry) =>
          entry.tab === "files" &&
          (entry.validator.sourceScope !== scope || entry.validator.trustMode !== trustMode),
      );
      return acquire(fileSurfaceKey(path));
    }

    /** @type {MetabrowserSurfaceStore["resumeFile"]} */
    function resumeFile(entry, options) {
      if (!entry || entry.disposed || !options.isCurrent()) {
        return false;
      }
      if (options.mode === "clean") {
        if (
          options.refreshMounted ||
          options.active ||
          entry.validator.revalidateFile ||
          entry.validator.rerenderRequired ||
          options.needsRevalidate ||
          (options.cached ? entry.validator.etag !== options.etag : entry.kind !== "folder")
        ) {
          return false;
        }
      } else if (
        entry.validator.rerenderRequired ||
        options.active ||
        entry.validator.etag !== options.etag
      ) {
        return false;
      }
      if (
        surfaces.get(entry.key) !== entry ||
        (previewPane && !previewPane.isCurrent(options.claim))
      ) {
        return false;
      }
      const resumed = resume(entry.key, {
        claim: options.claim,
        restoreScroll: !options.hasFragment,
        suppressScrollRestore: options.hasFragment,
        previewOwner: "file",
        onBeforeResume: () => {
          options.onBeforeResume?.();
          clearUnmanagedHosts(options.preview);
        },
      });
      if (!resumed) {
        return false;
      }
      if (options.mode === "304") {
        resumed.validator.revalidateFile = false;
      }
      if (options.preferredViewId && options.preferredViewId !== resumed.activeViewId) {
        options.showTab(options.preferredViewId);
      }
      options.onAfterResume?.();
      return true;
    }

    /** @type {MetabrowserSurfaceStore["evict"]} */
    function evict(keyOrPredicate) {
      if (keyOrPredicate === undefined) {
        const all = Array.from(surfaces.values());
        let evicted = 0;
        for (const entry of all) {
          if (!entry.disposed) {
            disposeEntry(entry);
            evicted += 1;
          }
        }
        return evicted;
      }
      if (typeof keyOrPredicate === "string") {
        const entry = surfaces.get(keyOrPredicate);
        if (!entry || entry.disposed) {
          return 0;
        }
        disposeEntry(entry);
        return 1;
      }
      const matched = Array.from(surfaces.values()).filter(
        (entry) => !entry.disposed && keyOrPredicate(entry),
      );
      let evicted = 0;
      for (const entry of matched) {
        if (!entry.disposed) {
          disposeEntry(entry);
          evicted += 1;
        }
      }
      return evicted;
    }

    /** @type {MetabrowserSurfaceStore["clearPins"]} */
    function clearPins() {
      tabPinned.clear();
      enforceBudgets();
    }

    /** @type {MetabrowserSurfaceStore["active"]} */
    function active() {
      return activeEntry && !activeEntry.disposed ? activeEntry : null;
    }

    /** @type {MetabrowserSurfaceStore["stats"]} */
    function stats() {
      let connectedSurfaces = 0;
      let detachedSurfaces = 0;
      let connectedDomNodes = 0;
      let totalDomNodes = 0;
      let totalRawPayloadBytes = 0;
      let totalBackingBytes = 0;

      for (const entry of surfaces.values()) {
        if (entry.disposed) {
          continue;
        }
        totalDomNodes += entry.weight.domNodes;
        totalRawPayloadBytes += entry.weight.rawPayloadBytes;
        totalBackingBytes += entry.weight.backingBytes;
        if (entry.tier === "connected-hidden") {
          connectedSurfaces += 1;
          connectedDomNodes += entry.weight.domNodes;
        } else if (entry.tier === "detached") {
          detachedSurfaces += 1;
        }
      }

      /** @type {Record<string, string>} */
      const pinnedKeys = {};
      for (const [tab, key] of tabPinned.entries()) {
        pinnedKeys[tab] = key;
      }

      return Object.freeze({
        activeKey: activeEntry && !activeEntry.disposed ? activeEntry.key : null,
        stagedKey:
          pendingStage && !pendingStage.cancelled && !pendingStage.committed
            ? pendingStage.key
            : null,
        totalSurfaces: surfaces.size,
        connectedSurfaces,
        detachedSurfaces,
        connectedDomNodes,
        totalDomNodes,
        totalRawPayloadBytes,
        totalBackingBytes,
        pinnedKeys: Object.freeze(pinnedKeys),
        budgets: Object.freeze({ ...budgets }),
      });
    }

    /** @type {MetabrowserSurfaceStore["disposeAll"]} */
    function disposeAll() {
      cancelStage();
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;
      for (const entry of Array.from(surfaces.values())) {
        disposeEntry(entry);
      }
      tabPinned.clear();
    }

    /** @type {MetabrowserSurfaceStore["handlePageHide"]} */
    function handlePageHide(persisted) {
      cancelStage();
      if (!persisted) {
        for (const entry of Array.from(surfaces.values())) {
          if (entry !== activeEntry) {
            disposeEntry(entry);
          }
        }
        return;
      }
      if (bfcacheSuspended || !activeEntry || activeEntry.disposed) {
        return;
      }
      const currentPane = resolvePane();
      if (currentPane && typeof currentPane.scrollTop === "number") {
        activeEntry.scrollTop = currentPane.scrollTop;
      }
      bfcacheSuspended = true;
      bfcacheSuspendedKey = activeEntry.key;
      if (!activeEntry.lifecycleSuspended) {
        activeEntry.lifecycleSuspended = true;
        if (typeof activeEntry.lifecycle.suspend === "function") {
          try {
            activeEntry.lifecycle.suspend("bfcache");
          } catch (error) {
            onDisposeError(error);
          }
        }
      }
    }

    /** @type {MetabrowserSurfaceStore["handlePageShow"]} */
    function handlePageShow(persisted) {
      if (!persisted || !bfcacheSuspended) {
        return;
      }
      const key = bfcacheSuspendedKey;
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;
      if (!activeEntry || activeEntry.disposed || activeEntry.key !== key) {
        return;
      }
      const currentThemeEpoch = getThemeEpoch();
      const currentFontEpoch = getFontEpoch();
      const themeEpochChanged = activeEntry.validator.themeEpoch !== currentThemeEpoch;
      const fontEpochChanged = activeEntry.validator.fontEpoch !== currentFontEpoch;
      activeEntry.validator.themeEpoch = currentThemeEpoch;
      activeEntry.validator.fontEpoch = currentFontEpoch;
      if (activeEntry.lifecycleSuspended) {
        activeEntry.lifecycleSuspended = false;
        if (typeof activeEntry.lifecycle.resume === "function") {
          try {
            activeEntry.lifecycle.resume({
              reason: "bfcache",
              themeEpochChanged,
              fontEpochChanged,
              themeEpoch: currentThemeEpoch,
              fontEpoch: currentFontEpoch,
            });
          } catch (error) {
            onDisposeError(error);
          }
        }
      }
    }

    /** @type {MetabrowserSurfaceStore["updateActivePaneAttrs"]} */
    function updateActivePaneAttrs(paneAttrs, activeViewId) {
      if (!activeEntry || activeEntry.disposed) {
        return;
      }
      activeEntry.paneAttrs = { ...activeEntry.paneAttrs, ...paneAttrs };
      if (activeViewId !== undefined) {
        if (activeViewId !== activeEntry.activeViewId) {
          activeEntry.weightDirty = true;
        }
        activeEntry.activeViewId = activeViewId;
      }
      applyPaneAttrs(resolvePane(), activeEntry.paneAttrs, activeEntry.previewOwner);
    }

    /** @type {MetabrowserSurfaceStore["updateEntryMeta"]} */
    function updateEntryMeta(host, meta) {
      if (!host || !meta) {
        return false;
      }
      if (
        pendingStage &&
        !pendingStage.cancelled &&
        !pendingStage.committed &&
        pendingStage.host === host
      ) {
        if (typeof meta.preferDetached === "boolean") {
          pendingStage.preferDetached = meta.preferDetached;
        }
        let extra = stageMeta.get(pendingStage);
        if (!extra) {
          extra = { dependentPaths: new Set(), rawPayloadBytes: null, deltaRawPayloadBytes: 0 };
          stageMeta.set(pendingStage, extra);
        }
        if (meta.dependentPaths) {
          for (const dep of meta.dependentPaths) {
            if (typeof dep === "string") {
              extra.dependentPaths.add(dep);
            }
          }
        }
        if (
          typeof meta.rawPayloadBytes === "number" &&
          Number.isFinite(meta.rawPayloadBytes) &&
          meta.rawPayloadBytes >= 0
        ) {
          extra.rawPayloadBytes = Math.floor(meta.rawPayloadBytes);
          extra.deltaRawPayloadBytes = 0;
        }
        if (
          typeof meta.deltaRawPayloadBytes === "number" &&
          Number.isFinite(meta.deltaRawPayloadBytes)
        ) {
          extra.deltaRawPayloadBytes += Math.floor(meta.deltaRawPayloadBytes);
        }
        return true;
      }

      /** @type {SurfaceEntry | null} */
      let target = null;
      for (const entry of surfaces.values()) {
        if (!entry.disposed && entry.host === host) {
          target = entry;
          break;
        }
      }
      if (!target) {
        return false;
      }
      if (typeof meta.preferDetached === "boolean") {
        target.preferDetached = meta.preferDetached;
      }
      if (meta.dependentPaths) {
        if (!target.validator.dependentPaths) {
          target.validator.dependentPaths = new Set();
        }
        for (const dep of meta.dependentPaths) {
          if (typeof dep === "string") {
            target.validator.dependentPaths.add(dep);
          }
        }
      }
      if (
        typeof meta.rawPayloadBytes === "number" &&
        Number.isFinite(meta.rawPayloadBytes) &&
        meta.rawPayloadBytes >= 0
      ) {
        target.weight.rawPayloadBytes = Math.floor(meta.rawPayloadBytes);
      }
      if (
        typeof meta.deltaRawPayloadBytes === "number" &&
        Number.isFinite(meta.deltaRawPayloadBytes)
      ) {
        target.weight.rawPayloadBytes = Math.max(
          0,
          target.weight.rawPayloadBytes + Math.floor(meta.deltaRawPayloadBytes),
        );
      }
      target.weightDirty = true;
      if (target !== activeEntry) {
        refreshEntryWeightFull(target, target.weight.rawPayloadBytes);
        if (target.preferDetached && target.tier === "connected-hidden") {
          demoteToDetached(target);
        }
        if (exceedsSingleSurfaceCaps(target)) {
          runBoundedTrim(target, () => exceedsSingleSurfaceCaps(target));
        }
        if (target.disposed) {
          return true;
        }
        if (exceedsSingleSurfaceCaps(target)) {
          target.retainable = false;
          disposeEntry(target);
          return true;
        }
      }
      enforceBudgets();
      return true;
    }

    /** @type {MetabrowserSurfaceStore["reconfigure"]} */
    function reconfigure(nextOptions) {
      if (nextOptions.pane !== undefined) {
        pane = nextOptions.pane;
      }
      if (nextOptions.previewPane !== undefined) {
        previewPane = nextOptions.previewPane;
      }
      if (nextOptions.onActivated !== undefined) {
        onActivated = nextOptions.onActivated;
      }
      if (nextOptions.onSyncPane !== undefined) {
        onSyncPane = nextOptions.onSyncPane;
      }
      if (nextOptions.onDisposeError !== undefined) {
        onDisposeError = nextOptions.onDisposeError;
      }
      if (nextOptions.preferDetachedAll !== undefined) {
        preferDetachedAll = nextOptions.preferDetachedAll;
      }
      if (nextOptions.getThemeEpoch !== undefined) {
        getThemeEpoch = nextOptions.getThemeEpoch;
      }
      if (nextOptions.getFontEpoch !== undefined) {
        getFontEpoch = nextOptions.getFontEpoch;
      }
      if (nextOptions.getDocument !== undefined) {
        getDocument = nextOptions.getDocument;
      }
      if (nextOptions.budgets) {
        budgets = { ...budgets, ...nextOptions.budgets };
        enforceBudgets();
      }
    }

    return Object.freeze({
      adopt,
      acquire,
      acquireValidFile,
      isStageCurrent,
      stage,
      commit,
      cancelStage,
      resume,
      resumeFile,
      suspendActive,
      markDirty,
      markFilesDirty,
      markAllFilesDirty,
      handleCacheCleared,
      evict,
      evictFile,
      mountUnmanaged,
      clearPins,
      clearHomePins,
      active,
      stats,
      disposeAll,
      handlePageHide,
      handlePageShow,
      updateActivePaneAttrs,
      updateEntryMeta,
      reconfigure,
    });
  }

  /** @type {MetabrowserSurfaceStore | null} */
  let shellStore = null;
  let shellPageListenersAttached = false;

  /**
   * Adopt `window.__metabrowserPendingSurface` if present and clear the slot.
   *
   * @param {MetabrowserSurfaceStore} store
   */
  function adoptPendingGlobal(store) {
    const pending = window.__metabrowserPendingSurface;
    if (!pending) {
      return;
    }
    window.__metabrowserPendingSurface = null;
    store.adopt(pending);
  }

  /**
   * Return (and lazily initialize) the shell's singleton surface store.
   *
   * @param {MetabrowserSurfaceStoreOptions} [options]
   * @returns {MetabrowserSurfaceStore}
   */
  function shell(options) {
    if (!shellStore) {
      shellStore = create({
        onActivated(entry) {
          window.MetabrowserPageLabels?.surfaceActivated?.(entry.host);
        },
        ...(options ?? {}),
      });
      if (!shellPageListenersAttached && typeof window.addEventListener === "function") {
        shellPageListenersAttached = true;
        window.addEventListener("pagehide", (event) => {
          shellStore?.handlePageHide(Boolean(event?.persisted));
        });
        window.addEventListener("pageshow", (event) => {
          shellStore?.handlePageShow(Boolean(event?.persisted));
        });
      }
      adoptPendingGlobal(shellStore);
    } else if (options) {
      shellStore.reconfigure(options);
      adoptPendingGlobal(shellStore);
    } else {
      adoptPendingGlobal(shellStore);
    }
    return shellStore;
  }

  window.MetabrowserSurfaceStore = Object.freeze({
    DEFAULT_BUDGETS,
    PREFER_DETACHED_KINDS,
    RETAINABLE_FILE_KINDS,
    create,
    shell,
    activePreviewRoot,
    clearUnmanagedHosts,
    currentTrustMode,
    fileSurfaceKey,
    fileSurfaceScope,
    isActivePreviewHost,
    isRetainableFile,
    isRetainedDetached,
    measureWeight,
  });

  // Auto-adopt a cold-loaded surface committed before this script evaluated.
  if (window.__metabrowserPendingSurface) {
    shell();
  }
})();
