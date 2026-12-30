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
   * Default surface retention budgets.
   *
   * Starting defaults chosen to keep DOM layout cost and WebContent/Chrome RSS
   * bounded across long sessions; refine from paired `transitions.mjs` +
   * `memory_guard.py` / `wkprobe.mjs` measurements in Chrome and WKWebView.
   *
   * @type {Readonly<SurfaceStoreBudgets>}
   */
  const DEFAULT_BUDGETS = Object.freeze({
    /** Maximum Tier 1 connected-hidden surfaces alongside the active surface. */
    maxConnectedSurfaces: 4,
    /** Maximum aggregate DOM nodes across Tier 1 connected-hidden surfaces. */
    maxConnectedDomNodes: 25_000,
    /** Maximum total retained surfaces across active + Tier 1 + Tier 2. */
    maxRetainedSurfaces: 12,
    /** Maximum aggregate DOM nodes across all retained surfaces. */
    maxRetainedDomNodes: 80_000,
    /** Maximum aggregate raw payload bytes across all retained surfaces (16 MiB). */
    maxRetainedRawBytes: 16 * 1024 * 1024,
    /** Maximum aggregate decoded image + canvas backing bytes (64 MiB). */
    maxRetainedBackingBytes: 64 * 1024 * 1024,
    /** Single-surface DOM node ceiling above which a surface disposes on leave. */
    maxSingleSurfaceDomNodes: 40_000,
    /** Single-surface raw payload ceiling above which a surface disposes on leave (8 MiB). */
    maxSingleSurfaceRawBytes: 8 * 1024 * 1024,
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
   * Kinds that must dispose on leave (viewer processes or sandboxed iframes that
   * reload on detach/reattach).
   *
   * @type {ReadonlySet<string>}
   */
  const NON_RETAINABLE_KINDS = Object.freeze(new Set(["pdf", "html"]));

  /** Dataset keys mirrored onto `#preview-pane` when a surface activates. */
  const MIRRORED_PANE_KEYS = ["activeView", "renderedPath", "printable", "printProfile"];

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
   * Estimate a surface host's composite memory weight: DOM node count, retained
   * raw payload bytes, and decoded image + canvas backing-store bytes.
   *
   * @param {Element | null | undefined} host
   * @param {number} [rawPayloadBytes]
   * @returns {SurfaceWeight}
   */
  function measureWeight(host, rawPayloadBytes = 0) {
    const safeRaw =
      typeof rawPayloadBytes === "number" && Number.isFinite(rawPayloadBytes) && rawPayloadBytes > 0
        ? Math.floor(rawPayloadBytes)
        : 0;
    if (!host || typeof host.getElementsByTagName !== "function") {
      return { domNodes: 0, rawPayloadBytes: safeRaw, backingBytes: 0 };
    }
    const all = host.getElementsByTagName("*");
    const domNodes = typeof all?.length === "number" ? all.length : 0;
    let backingBytes = 0;
    const images = host.getElementsByTagName("img");
    if (images && typeof images.length === "number") {
      for (let i = 0; i < images.length; i += 1) {
        const img = /** @type {HTMLImageElement} */ (images[i]);
        const w =
          typeof img.naturalWidth === "number" && img.naturalWidth > 0 ? img.naturalWidth : 0;
        const h =
          typeof img.naturalHeight === "number" && img.naturalHeight > 0 ? img.naturalHeight : 0;
        backingBytes += w * h * 4;
      }
    }
    const canvases = host.getElementsByTagName("canvas");
    if (canvases && typeof canvases.length === "number") {
      for (let i = 0; i < canvases.length; i += 1) {
        const canvas = /** @type {HTMLCanvasElement} */ (canvases[i]);
        const w = typeof canvas.width === "number" && canvas.width > 0 ? canvas.width : 0;
        const h = typeof canvas.height === "number" && canvas.height > 0 ? canvas.height : 0;
        backingBytes += w * h * 4;
      }
    }
    return { domNodes, rawPayloadBytes: safeRaw, backingBytes };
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
   * @param {string} path
   * @param {{ has(key: string): boolean } | null | undefined} [activeFiles]
   * @returns {boolean}
   */
  function isRetainableFile(kind, path, activeFiles) {
    if (!kind || kind === "error" || NON_RETAINABLE_KINDS.has(kind)) {
      return false;
    }
    return !activeFiles?.has(path);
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
    /** @type {SurfaceEntry | null} */
    let activeEntry = null;
    /** @type {SurfaceStage | null} */
    let pendingStage = null;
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
     * Dispose a surface entry at most once. Re-entrancy safe.
     *
     * @param {SurfaceEntry} entry
     */
    function disposeEntry(entry) {
      if (entry.disposed) {
        return;
      }
      entry.disposed = true;
      if (surfaces.get(entry.key) === entry) {
        surfaces.delete(entry.key);
      }
      if (tabPinned.get(entry.tab) === entry.key) {
        tabPinned.delete(entry.tab);
      }
      if (activeEntry === entry) {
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

    function enforceBudgets() {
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

      // Step 2: Total retained composite caps -> evict non-active entries.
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
      if (
        totalSurfaces <= budgets.maxRetainedSurfaces &&
        totalDomNodes <= budgets.maxRetainedDomNodes &&
        totalRawBytes <= budgets.maxRetainedRawBytes &&
        totalBackingBytes <= budgets.maxRetainedBackingBytes
      ) {
        return;
      }
      candidates.sort(compareEvictionPriority);
      for (const candidate of candidates) {
        if (
          totalSurfaces <= budgets.maxRetainedSurfaces &&
          totalDomNodes <= budgets.maxRetainedDomNodes &&
          totalRawBytes <= budgets.maxRetainedRawBytes &&
          totalBackingBytes <= budgets.maxRetainedBackingBytes
        ) {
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
    }

    /**
     * Suspend `entry` (or dispose it if non-retainable, if `suspend()` throws,
     * or if its post-suspend weight exceeds single-surface ceilings).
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
      if (entry.disposed) {
        return;
      }
      // Re-measure after suspend() so views like treemap that zero canvases
      // on suspend reflect ~0 backing bytes in the retained pool.
      entry.weight = measureWeight(entry.host, entry.weight.rawPayloadBytes);
      if (
        entry.weight.domNodes > budgets.maxSingleSurfaceDomNodes ||
        entry.weight.rawPayloadBytes > budgets.maxSingleSurfaceRawBytes ||
        entry.weight.backingBytes > budgets.maxRetainedBackingBytes
      ) {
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
          : !NON_RETAINABLE_KINDS.has(pending.kind);
      const preferDetached =
        typeof pending.preferDetached === "boolean"
          ? pending.preferDetached
          : PREFER_DETACHED_KINDS.has(pending.kind);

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
        weight: measureWeight(pending.host, pending.rawPayloadBytes ?? 0),
        tier: "active",
        disposers: Array.isArray(pending.disposers) ? [...pending.disposers] : [],
        lifecycle: pending.lifecycle ?? {},
        paneAttrs: pending.paneAttrs ? { ...pending.paneAttrs } : {},
        previewOwner: pending.previewOwner ?? null,
        disposed: false,
        lastUsedSeq: seq,
      };

      surfaces.set(entry.key, entry);
      activeEntry = entry;
      tabPinned.set(entry.tab, entry.key);
      if (pending.paneAttrs || pending.previewOwner !== undefined) {
        applyPaneAttrs(currentPane, entry.paneAttrs, entry.previewOwner);
      }
      enforceBudgets();
      onSyncPane?.();
      return entry;
    }

    /** @type {MetabrowserSurfaceStore["acquire"]} */
    function acquire(key) {
      const entry = surfaces.get(key);
      return entry && !entry.disposed ? entry : null;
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
          : !NON_RETAINABLE_KINDS.has(spec.kind);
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
        validator: normalizeValidator(meta.validator, getThemeEpoch, getFontEpoch),
        weight: measureWeight(targetStage.host, meta.rawPayloadBytes ?? 0),
        tier: "active",
        disposers: [...stageDisposers, ...metaDisposers],
        lifecycle: meta.lifecycle ?? {},
        paneAttrs: meta.paneAttrs ? { ...meta.paneAttrs } : {},
        previewOwner: meta.previewOwner ?? null,
        disposed: false,
        lastUsedSeq: seq,
      };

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
      bfcacheSuspended = false;
      bfcacheSuspendedKey = null;

      if (activeEntry && activeEntry !== entry) {
        suspendEntry(activeEntry, "resume");
      }
      if (entry.disposed) {
        return null;
      }

      const currentPane = resolvePane();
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

      if (previewPane && resumeOptions.settleOutcome !== false) {
        previewPane.settle(claim, "content");
      }

      const currentThemeEpoch = getThemeEpoch();
      const currentFontEpoch = getFontEpoch();
      const themeEpochChanged = entry.validator.themeEpoch !== currentThemeEpoch;
      const fontEpochChanged = entry.validator.fontEpoch !== currentFontEpoch;
      entry.validator.themeEpoch = currentThemeEpoch;
      entry.validator.fontEpoch = currentFontEpoch;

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
          return null;
        }
      }
      if (entry.disposed) {
        return null;
      }

      if (currentPane && resumeOptions.restoreScroll !== false) {
        currentPane.scrollTop =
          typeof resumeOptions.scrollTop === "number" ? resumeOptions.scrollTop : entry.scrollTop;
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
      if (!activeEntry) {
        return;
      }
      suspendEntry(activeEntry, reason);
    }

    /** @type {MetabrowserSurfaceStore["markDirty"]} */
    function markDirty(keyOrPredicate, flags) {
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
            if (deps.has(p)) {
              depHit = true;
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
      if (path) {
        return evict((entry) => entry.tab === "files" && entry.host.dataset.renderedPath === path);
      }
      return evict((entry) => entry.tab === "files");
    }

    /** @type {MetabrowserSurfaceStore["mountUnmanaged"]} */
    function mountUnmanaged(targetPane, content, reason = "handoff") {
      suspendActive(reason);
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
      if (options.mode === "304") {
        entry.validator.revalidateFile = false;
      }
      options.onBeforeResume();
      clearUnmanagedHosts(options.preview);
      const resumed = resume(entry.key, {
        claim: options.claim,
        restoreScroll: !options.hasFragment,
        previewOwner: "file",
      });
      if (!resumed) {
        return false;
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
      if (typeof activeEntry.lifecycle.suspend === "function") {
        try {
          activeEntry.lifecycle.suspend("bfcache");
        } catch (error) {
          onDisposeError(error);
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

    /** @type {MetabrowserSurfaceStore["updateActivePaneAttrs"]} */
    function updateActivePaneAttrs(paneAttrs, activeViewId) {
      if (!activeEntry || activeEntry.disposed) {
        return;
      }
      activeEntry.paneAttrs = { ...activeEntry.paneAttrs, ...paneAttrs };
      if (activeViewId !== undefined) {
        activeEntry.activeViewId = activeViewId;
      }
      applyPaneAttrs(resolvePane(), activeEntry.paneAttrs, activeEntry.previewOwner);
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
    NON_RETAINABLE_KINDS,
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
