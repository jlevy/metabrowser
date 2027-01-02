// Generic file-preview composition shared by the shell and browserless sessions.

(() => {
  if (window.MetabrowserViewComposition) {
    return;
  }

  /**
   * @param {Array<() => void>} disposers
   * @param {(error: unknown) => void} onError
   */
  function disposeAll(disposers, onError) {
    for (const dispose of disposers) {
      try {
        dispose();
      } catch (error) {
        onError(error);
      }
    }
  }

  /**
   * Release every plugin key attached to an element inside `container`, the net under a
   * view's own `dispose()`: through the plugin shortcut facade once it has loaded, and
   * before then in the SDK's queue, which holds every key attached until it loads.
   *
   * @param {HTMLElement} container
   */
  function releaseShortcutsWithin(container) {
    const facade = window.MetabrowserPluginShortcuts;
    if (facade) {
      facade.releaseWithin(container);
      return;
    }
    const Node = window.Node;
    const queue = window.MetabrowserPluginHost?.shortcutQueue ?? new Set();
    for (const queued of queue) {
      // What the plugin passed is checked only when the facade takes it.
      if (typeof Node === "function" && queued.element instanceof Node) {
        if (container.contains(queued.element)) {
          // The queue lets go of the element as well as the key.
          queue.delete(queued);
        }
      }
    }
  }

  /**
   * Own the transfer from a staged preview to the active preview.
   *
   * A stage may be cancelled before commit. Once committed, its disposer list
   * stays live so a lazily mounted tab can join the active lifecycle later.
   *
   * @param {{onDisposeError?: (error: unknown) => void}=} options
   */
  function createLifecycle(options = {}) {
    const onDisposeError = options.onDisposeError ?? ((error) => console.error(error));
    /** @type {Array<() => void>} */
    let activeDisposers = [];

    return Object.freeze({
      begin() {
        /** @type {Array<() => void>} */
        const disposers = [];
        /** @type {"staged" | "installed" | "cancelled"} */
        let state = "staged";
        return Object.freeze({
          disposers,
          cancel() {
            if (state !== "staged") {
              return false;
            }
            state = "cancelled";
            disposeAll(disposers, onDisposeError);
            return true;
          },
          /** @param {() => void} replace */
          commit(replace) {
            if (state !== "staged") {
              return false;
            }
            const previous = activeDisposers;
            activeDisposers = [];
            disposeAll(previous, onDisposeError);
            try {
              replace();
            } catch (error) {
              state = "cancelled";
              disposeAll(disposers, onDisposeError);
              throw error;
            }
            activeDisposers = disposers;
            state = "installed";
            return true;
          },
        });
      },
      disposeActive() {
        const previous = activeDisposers;
        activeDisposers = [];
        disposeAll(previous, onDisposeError);
      },
    });
  }

  /**
   * Resolve the server's ordered view descriptors only after this kind's
   * manifest-owned assets have settled.
   *
   * @param {{
   *   kind: string,
   *   views: Array<MetabrowserPublicViewDescriptor>,
   *   preferredViewId?: string,
   *   ensureKindAssets: (kind: string) => Promise<void>,
   *   getRegisteredView: (kind: string, viewId: string) => MetabrowserPublicViewSpec | null | undefined,
   *   isCurrent?: () => boolean,
   * }} options
   * @returns {Promise<MetabrowserPublicPreparedViewComposition>}
   */
  async function prepare(options) {
    if (!options || typeof options.kind !== "string" || !options.kind) {
      throw new TypeError("view composition requires a non-empty kind");
    }
    if (!Array.isArray(options.views)) {
      throw new TypeError("view composition requires an ordered view list");
    }
    await options.ensureKindAssets(options.kind);
    if (options.isCurrent && !options.isCurrent()) {
      return Object.freeze({ initialView: null, status: "cancelled", views: [] });
    }
    const offeredPlugins = window.METABROWSER_SETTINGS?.OFFERED_VIEW_PLUGINS?.[options.kind];
    const loadPlugin = window.metabrowser?.plugins?.load;
    if (offeredPlugins && typeof loadPlugin === "function") {
      /** @type {Set<string>} */
      const extraPlugins = new Set();
      for (const view of options.views) {
        if (!options.getRegisteredView(options.kind, view.id)) {
          const owner = offeredPlugins[view.id];
          if (typeof owner === "string" && owner) {
            extraPlugins.add(owner);
          }
        }
      }
      if (extraPlugins.size > 0) {
        await Promise.all(
          Array.from(extraPlugins, (name) => loadPlugin(name).catch(() => undefined)),
        );
        if (options.isCurrent && !options.isCurrent()) {
          return Object.freeze({ initialView: null, status: "cancelled", views: [] });
        }
      }
    }
    const preferredViewId = options.preferredViewId;
    const initialView =
      options.views.find((view) => view.id === preferredViewId) ??
      options.views.find((view) => view.default) ??
      options.views[0] ??
      null;
    const views = options.views.map((view) =>
      Object.freeze({
        renderer: options.getRegisteredView(options.kind, view.id) ?? null,
        view,
      }),
    );
    return Object.freeze({ initialView, status: "ready", views: Object.freeze(views) });
  }

  /** @param {MetabrowserPublicViewDescriptor} view @param {(value: unknown) => string} esc */
  function viewMetaAttrs(view, esc) {
    const printable = /** @type {unknown} */ (view.printable);
    const isPrintable = printable === true || printable === "true" || printable === "1";
    const profile = view.print_profile || "plain";
    const runtime = view.render_runtime;
    let attrs = ` data-printable="${isPrintable}" data-print-profile="${esc(profile)}"`;
    if (runtime) {
      attrs += ` data-render-runtime="${esc(runtime)}"`;
    }
    if (runtime === "kpress") {
      attrs += ' data-kpress-enabled="true"';
    }
    return attrs;
  }

  /**
   * The tabs and empty hosts for a file or folder's prepared views. A single tab
   * keeps the same height as any other bar, without a shortcut for switching views.
   *
   * @param {MetabrowserPublicPreparedViewComposition["views"]} views
   * @param {string | undefined} activeId
   * @param {(value: unknown) => string} esc
   */
  function renderTabs(views, activeId, esc) {
    if (views.length === 0) {
      return '<div class="tab-bar" aria-hidden="true"><span class="tab-btn tab-slot">&nbsp;</span></div>';
    }
    const keyedBar = views.length > 1;
    let html = '<div class="tab-bar" role="tablist">';
    for (const { view } of views) {
      const isActive = view.id === activeId;
      const viewKey =
        typeof view.key === "string" && view.key ? ` data-view-key="${esc(view.key)}"` : "";
      html +=
        '<button class="tab-btn' +
        (isActive ? " active" : "") +
        '" type="button" role="tab" aria-selected="' +
        (isActive ? "true" : "false") +
        '" data-tab="' +
        esc(view.id) +
        '"' +
        (keyedBar ? viewKey : "") +
        (view.default ? ' data-default-view="true"' : "") +
        viewMetaAttrs(view, esc) +
        ">" +
        esc(view.label) +
        "</button>";
    }
    html += "</div>";
    for (const { renderer, view } of views) {
      const isActive = view.id === activeId;
      const containerClass = view.container_class || "content-body";
      const hiddenClass = isActive ? "" : " view-tab-panel-hidden";
      const hiddenAttrs = isActive ? "" : ' inert aria-hidden="true"';
      const padding = view.id === "raw" || view.id === "source" ? "padding-block:0;" : "";
      html +=
        '<div class="' +
        containerClass +
        hiddenClass +
        '" data-tab-content="' +
        view.id +
        '"' +
        (renderer ? ` data-plugin-view="${esc(view.id)}"` : "") +
        viewMetaAttrs(view, esc) +
        ' data-active-view="false"' +
        hiddenAttrs +
        (padding ? ` style="${padding}"` : "") +
        ">" +
        (renderer
          ? ""
          : '<div class="preview-empty" role="alert">This view is unavailable. Reload the page to try again.</div>') +
        "</div>";
    }
    return html;
  }

  /** @type {WeakMap<HTMLElement, NonNullable<MetabrowserPublicViewRenderHandle["refresh"]>>} */
  const refreshers = new WeakMap();
  /** @type {WeakMap<HTMLElement, MetabrowserPublicViewRenderHandle>} */
  const mountedHandles = new WeakMap();
  /** @type {((host: HTMLElement, tabId: string) => void) | null} */
  let onTabSelectedCallback = null;

  /**
   * True when `el` is `#preview-pane` or the active `.preview-surface-host` directly
   * mounted inside `#preview-pane`.
   *
   * @param {Element | null | undefined} el
   * @returns {boolean}
   */
  function isActivePreviewHost(el) {
    const store = window.MetabrowserSurfaceStore;
    if (typeof store?.isActivePreviewHost === "function") {
      return store.isActivePreviewHost(el);
    }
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
   * @param {HTMLElement} host
   * @returns {HTMLElement | null}
   */
  function previewPaneOf(host) {
    if (host.id === "preview-pane") {
      return host;
    }
    if (
      host.classList?.contains("preview-surface-host") &&
      host.parentElement?.id === "preview-pane"
    ) {
      return host.parentElement;
    }
    return null;
  }

  /**
   * Create a connected, inert staging container inside `preview`.
   *
   * @param {HTMLElement} preview
   * @param {{ surfaceHost?: boolean, key?: string }} [options]
   * @returns {HTMLElement}
   */
  function createStage(preview, options = {}) {
    const stage = document.createElement("div");
    stage.className = options.surfaceHost
      ? "preview-surface-host preview-file-stage"
      : "preview-file-stage";
    if (options.surfaceHost) {
      stage.dataset.surfaceState = "staged";
      if (options.key) {
        stage.dataset.surfaceKey = options.key;
      }
    }
    stage.setAttribute("aria-hidden", "true");
    stage.inert = true;
    preview.appendChild(stage);
    return stage;
  }

  /**
   * Collect retention metadata (`dependentPaths`, `preferDetached`) from every
   * mounted view handle under `host`.
   *
   * @param {HTMLElement} host
   * @returns {{ dependentPaths: Set<string>, preferDetached: boolean }}
   */
  function collectSurfaceMeta(host) {
    /** @type {Set<string>} */
    const dependentPaths = new Set();
    let preferDetached = false;
    for (const container of host.querySelectorAll(":scope > [data-plugin-view]")) {
      if (!(container instanceof HTMLElement)) {
        continue;
      }
      const handle = mountedHandles.get(container);
      if (!handle) {
        continue;
      }
      if (handle.preferDetached === true) {
        preferDetached = true;
      }
      if (handle.dependentPaths instanceof Set) {
        for (const dep of handle.dependentPaths) {
          if (typeof dep === "string" && dep) {
            dependentPaths.add(dep);
          }
        }
      }
    }
    if (!preferDetached && host.querySelector(".kpress-doc, .metabrowser-kpress-host")) {
      preferDetached = true;
    }
    return { dependentPaths, preferDetached };
  }

  /**
   * Pause active view state and reversible view handles inside `host` without
   * disposing them.
   *
   * @param {HTMLElement} host
   */
  function suspend(host) {
    if (!host) {
      return;
    }
    cancelHighlightsWithin(host);
    for (const content of /** @type {NodeListOf<HTMLElement>} */ (
      host.querySelectorAll(":scope > [data-tab-content]")
    )) {
      window.MetabrowserViewState.setActive(content, false);
    }
    for (const container of host.querySelectorAll(":scope > [data-plugin-view]")) {
      if (
        !(container instanceof HTMLElement) ||
        container.classList.contains("view-tab-panel-hidden")
      ) {
        continue;
      }
      mountedHandles.get(container)?.suspend?.();
    }
  }

  /**
   * Restore active view state and reversible view handles inside `host`.
   * Only the active, non-hidden view container is resumed so hidden tabs keep
   * their observers, canvases, and theme holds suspended (B3).
   *
   * @param {HTMLElement} host
   */
  function resume(host) {
    if (!host) {
      return;
    }
    const activeId = host.dataset.activeView || null;
    for (const content of /** @type {NodeListOf<HTMLElement>} */ (
      host.querySelectorAll(":scope > [data-tab-content]")
    )) {
      const isActive = !!activeId && content.dataset.tabContent === activeId;
      window.MetabrowserViewState.setActive(content, isActive);
    }
    for (const container of host.querySelectorAll(":scope > [data-plugin-view]")) {
      if (
        !(container instanceof HTMLElement) ||
        container.classList.contains("view-tab-panel-hidden")
      ) {
        continue;
      }
      if (activeId && container.dataset.tabContent && container.dataset.tabContent !== activeId) {
        continue;
      }
      mountedHandles.get(container)?.resume?.();
    }
    scheduleHighlightCode(host);
  }

  /**
   * Dispose any pre-store pending surface record cleanly.
   *
   * @param {(error: unknown) => void} [onError]
   */
  function disposePendingSurface(onError) {
    const pending = window.__metabrowserPendingSurface;
    if (!pending) {
      return;
    }
    window.__metabrowserPendingSurface = null;
    const report = onError ?? ((error) => console.error("plugin dispose error:", error));
    try {
      pending.lifecycle?.dispose?.();
    } catch (error) {
      report(error);
    }
    if (Array.isArray(pending.disposers)) {
      disposeAll(pending.disposers.splice(0), report);
    }
    pending.host?.remove?.();
  }

  /** @returns {string} */
  function fileSurfaceScope() {
    const runtime = window.MetabrowserSurfaceStore;
    if (typeof runtime?.fileSurfaceScope === "function") {
      return runtime.fileSurfaceScope();
    }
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

  /**
   * Remove unmanaged active hosts and direct non-stage placeholders inside `#preview-pane`
   * without disturbing suspended Tier 1 `.preview-surface-host` siblings.
   *
   * @param {HTMLElement} preview
   */
  function clearUnmanagedHosts(preview) {
    const rt = window.MetabrowserSurfaceStore;
    if (typeof rt?.clearUnmanagedHosts === "function") {
      rt.clearUnmanagedHosts(preview);
      return;
    }
    for (const child of Array.from(preview.children ?? [])) {
      const el = /** @type {HTMLElement} */ (child);
      const isSurface = el.classList?.contains("preview-surface-host");
      if (
        (isSurface && el.dataset?.surfaceState === "active" && !el.dataset?.surfaceKey) ||
        (!isSurface && !el.classList?.contains("preview-file-stage"))
      ) {
        el.remove?.();
      }
    }
  }

  /**
   * Estimate retained raw payload bytes for a file/folder envelope without
   * expensive re-serialization of large trees (C6).
   *
   * @param {Record<string, any> | null | undefined} data
   * @returns {number}
   */
  function estimateRawPayloadBytes(data) {
    if (!data || typeof data !== "object") {
      return 0;
    }
    let bytes = 0;
    if (typeof data.content === "string") {
      bytes += data.content.length * 2;
    } else if (typeof data.body === "string") {
      bytes += data.body.length * 2;
    }
    if (bytes > 0) {
      return bytes;
    }
    if (typeof data.bytes_read === "number" && data.bytes_read > 0) {
      return Math.floor(data.bytes_read);
    }
    const kind = data.kind || data.type;
    if (
      kind === "structured" ||
      kind === "delimited" ||
      kind === "table" ||
      kind === "csv" ||
      kind === "tsv"
    ) {
      if (typeof data.size === "number" && data.size > 0) {
        return Math.min(Math.floor(data.size), 4 * 1024 * 1024);
      }
      if (Array.isArray(data.rows)) {
        return data.rows.length * 256;
      }
      if (typeof data.node_count === "number" && data.node_count > 0) {
        return data.node_count * 128;
      }
    }
    if (Array.isArray(data.events) && data.events.length > 0) {
      return data.events.length * 512;
    }
    if (Array.isArray(data.rows) && data.rows.length > 0) {
      return data.rows.length * 256;
    }
    return 0;
  }

  /**
   * Commit a staged file/folder `.preview-surface-host` into `MetabrowserSurfaceStore`
   * (or into `window.__metabrowserPendingSurface` before `surface-store.js` loads).
   *
   * @param {{
   *   preview: HTMLElement,
   *   stage: HTMLElement,
   *   surfaceStage: SurfaceStage | null,
   *   store: MetabrowserSurfaceStore | null,
   *   key: string,
   *   kind: string,
   *   path: string,
   *   claim: number,
   *   data: Record<string, any>,
   *   etag: string | null,
   *   retainable: boolean,
   *   disposersRef: { current: Array<() => void> },
   *   isCurrent?: () => boolean,
   *   previewPane?: { isCurrent?: (claim: number) => boolean } | null,
   *   onStopFolderHeader: () => void,
   *   onStartFolderHeader: (path: string) => void,
   *   onClearUnmanaged?: (preview: HTMLElement) => void,
   *   onAfterCommit: () => void,
   * }} options
   * @returns {boolean}
   */
  function commitFileSurface(options) {
    const { preview, stage, surfaceStage, store, key, kind, path, claim, data } = options;
    // B5: Verify claim and stage currency BEFORE stopping folder header subscriptions,
    // clearing unmanaged hosts, or stripping `.preview-file-stage` so a stale/superseded
    // commit never destroys a visible unmanaged surface.
    if (typeof options.isCurrent === "function" && !options.isCurrent()) {
      return false;
    }
    if (
      options.previewPane &&
      typeof options.previewPane.isCurrent === "function" &&
      !options.previewPane.isCurrent(claim)
    ) {
      return false;
    }
    if (store && surfaceStage) {
      if (surfaceStage.cancelled || surfaceStage.committed) {
        return false;
      }
      const isStageCurrent = /** @type {{ isStageCurrent?: (target: unknown) => boolean }} */ (
        /** @type {unknown} */ (store)
      ).isStageCurrent;
      if (
        typeof isStageCurrent === "function" &&
        !(isStageCurrent(surfaceStage) || isStageCurrent(stage))
      ) {
        return false;
      }
    }
    const frontViewId = stage.dataset.activeView || null;
    const surfaceMeta = collectSurfaceMeta(stage);
    /** @type {Record<string, string | null>} */
    const paneAttrs = {
      activeView: frontViewId,
      renderedPath: path,
      printable: stage.dataset.printable || "false",
      printProfile: stage.dataset.printProfile || "plain",
      renderRuntime: stage.dataset.renderRuntime || null,
      kpressEnabled: stage.dataset.kpressEnabled || null,
    };
    /** @type {SurfaceLifecycle} */
    const surfaceLifecycle = {
      suspend() {
        options.onStopFolderHeader();
        suspend(stage);
      },
      resume(resumeCtx) {
        resume(stage);
        if (
          (resumeCtx?.themeEpochChanged || resumeCtx?.fontEpochChanged) &&
          stage.querySelector(".kpress-math-render")
        ) {
          void window.metabrowser?.kpressInitMath?.(stage, { force: true });
        }
        if (data.kind === "folder") {
          options.onStartFolderHeader(path);
        }
      },
    };
    const validator = {
      etag: options.etag,
      trustMode:
        window.METABROWSER_SETTINGS?.CAPABILITIES?.active_content === true
          ? /** @type {"active"} */ ("active")
          : /** @type {"inert"} */ ("inert"),
      sourceScope: fileSurfaceScope(),
      dependentPaths: surfaceMeta.dependentPaths,
      revalidateFile: false,
      rerenderRequired: false,
    };
    const rawPayloadBytes = estimateRawPayloadBytes(data);
    options.onStopFolderHeader();
    if (typeof options.onClearUnmanaged === "function") {
      options.onClearUnmanaged(preview);
    } else {
      clearUnmanagedHosts(preview);
    }
    if (store && surfaceStage) {
      const committed = store.commit(surfaceStage, {
        validator,
        lifecycle: surfaceLifecycle,
        activeViewId: frontViewId,
        paneAttrs,
        previewOwner: "file",
        rawPayloadBytes,
        retainable: options.retainable,
        ...(surfaceMeta.preferDetached ? { preferDetached: true } : {}),
      });
      if (!committed) {
        return false;
      }
      options.disposersRef.current = committed.disposers;
      setActiveView(stage, frontViewId);
      options.onAfterCommit();
      return true;
    }
    disposePendingSurface();
    stage.classList.remove("preview-file-stage");
    stage.dataset.surfaceState = "active";
    stage.inert = false;
    stage.removeAttribute("aria-hidden");
    /** @type {PendingSurfaceRecord} */
    const pending = {
      host: stage,
      key,
      tab: "files",
      kind,
      claim,
      retainable: options.retainable,
      ...(surfaceMeta.preferDetached ? { preferDetached: true } : {}),
      validator,
      lifecycle: surfaceLifecycle,
      disposers: options.disposersRef.current,
      activeViewId: frontViewId,
      paneAttrs,
      previewOwner: "file",
      rawPayloadBytes,
    };
    window.__metabrowserPendingSurface = pending;
    let adopted = null;
    if (store) {
      adopted = store.adopt(pending);
      window.__metabrowserPendingSurface = null;
      if (adopted) {
        options.disposersRef.current = adopted.disposers;
      }
    }
    setActiveView(stage, frontViewId);
    // B8: Notify page labels / Back-Forward transition handler identically on the
    // pre-store commit path before surface-store.js loads (when adopted into the
    // store, adopt() already triggers onActivated).
    if (!adopted && window.__metabrowserPendingSurface === pending) {
      window.MetabrowserPageLabels?.surfaceActivated?.(stage);
    }
    options.onAfterCommit();
    return true;
  }

  /**
   * Build the fallback content body when a file declares no views.
   *
   * @param {Record<string, any>} data
   * @param {(bytes: number) => string} formatSize
   * @param {(summary: string, detail?: unknown) => string} previewErrorHtml
   * @returns {string}
   */
  function emptyViewsHtml(data, formatSize, previewErrorHtml) {
    if (data.type === "binary") {
      return `<div class="content-body"><div class="preview-empty">No preview is available for this binary file (${formatSize(data.size || 0)}).</div></div>`;
    }
    if (data.type === "error") {
      return `<div class="content-body">${previewErrorHtml("Could not preview this file.", data.error)}</div>`;
    }
    return "";
  }

  /**
   * Attempt an in-place refresh of a mounted folder host.
   *
   * @param {{
   *   host: HTMLElement | null,
   *   views: MetabrowserPublicPreparedViewComposition["views"],
   *   ctx: MetabrowserPublicRenderContext,
   *   data: Record<string, any>,
   *   isCurrent: () => boolean,
   *   store: MetabrowserSurfaceStore | null,
   *   onCommit?: () => void,
   * }} options
   * @returns {Promise<"refreshed" | "cancelled" | "rebuild">}
   */
  async function tryRefreshFolder(options) {
    if (!options.host) {
      return "rebuild";
    }
    const refreshed = await refresh(options.host, options.views, options.ctx, options.isCurrent);
    if (!options.isCurrent()) {
      return "cancelled";
    }
    if (!refreshed) {
      return "rebuild";
    }
    window.metabrowser?.folderContext?.seed(
      options.data.path,
      /** @type {Parameters<Window["metabrowser"]["folderContext"]["seed"]>[1]} */ (options.data),
    );
    const activeEntry = options.store?.active();
    if (activeEntry && activeEntry.host === options.host) {
      activeEntry.validator.revalidateFile = false;
      activeEntry.validator.rerenderRequired = false;
    }
    options.onCommit?.();
    return "refreshed";
  }

  /**
   * Begin staging a file/folder preview inside a `.preview-surface-host` element,
   * wired to `MetabrowserSurfaceStore` when loaded or a pre-store disposer bag before then.
   *
   * @param {{
   *   preview: HTMLElement,
   *   store: MetabrowserSurfaceStore | null,
   *   path: string,
   *   kind: string,
   *   claim: number,
   *   activeFiles: { has(key: string): boolean },
   * }} options
   */
  function beginFileStage(options) {
    const rt = window.MetabrowserSurfaceStore;
    const key = rt ? rt.fileSurfaceKey(options.path) : `file:${fileSurfaceScope()}:${options.path}`;
    const retainable = rt
      ? rt.isRetainableFile(options.kind, options.path, options.activeFiles)
      : options.kind !== "pdf" &&
        options.kind !== "html" &&
        options.kind !== "error" &&
        !options.activeFiles.has(options.path);
    const stage = createStage(options.preview, { surfaceHost: true, key });
    const surfaceStage = options.store
      ? options.store.stage({
          key,
          tab: "files",
          kind: options.kind,
          claim: options.claim,
          retainable,
          host: stage,
        })
      : null;
    /** @type {{ current: Array<() => void> }} */
    const disposersRef = { current: surfaceStage ? surfaceStage.disposers : [] };
    let cleaned = false;
    return {
      stage,
      /** @param {string | null} initialViewId */
      afterMarkup(initialViewId) {
        const slot = stage.querySelector(".view-header-end[data-counterpart]");
        if (slot) {
          void window.metabrowser?.mountCounterpart?.(slot, location.pathname);
        }
        setActiveView(stage, initialViewId);
      },
      liveDisposers() {
        const activeEntry = window.MetabrowserSurfaceStore?.shell()?.active();
        return activeEntry?.host === stage ? activeEntry.disposers : disposersRef.current;
      },
      cleanup() {
        if (cleaned) {
          return;
        }
        cleaned = true;
        if (options.store && surfaceStage) {
          options.store.cancelStage(surfaceStage);
        } else {
          disposeAll(disposersRef.current.splice(0), (error) =>
            console.error("plugin dispose error:", error),
          );
          stage.remove();
        }
      },
      /**
       * @param {{
       *   store: MetabrowserSurfaceStore | null,
       *   data: Record<string, any>,
       *   etag: string | null,
       *   isCurrent?: () => boolean,
       *   previewPane?: { isCurrent?: (claim: number) => boolean } | null,
       *   onStopFolderHeader: () => void,
       *   onStartFolderHeader: (path: string) => void,
       *   onClearUnmanaged?: (preview: HTMLElement) => void,
       *   onAfterCommit: () => void,
       * }} commitOptions
       */
      commit(commitOptions) {
        const liveRt = window.MetabrowserSurfaceStore;
        const retainOnLeave = liveRt
          ? liveRt.isRetainableFile(options.kind, options.path, options.activeFiles)
          : retainable && !options.activeFiles.has(options.path);
        return commitFileSurface({
          preview: options.preview,
          stage,
          surfaceStage,
          store: commitOptions.store,
          key,
          kind: options.kind,
          path: options.path,
          claim: options.claim,
          data: commitOptions.data,
          etag: commitOptions.etag,
          retainable: retainOnLeave,
          disposersRef,
          isCurrent: commitOptions.isCurrent,
          previewPane: commitOptions.previewPane,
          onStopFolderHeader: commitOptions.onStopFolderHeader,
          onStartFolderHeader: commitOptions.onStartFolderHeader,
          onClearUnmanaged: commitOptions.onClearUnmanaged,
          onAfterCommit: commitOptions.onAfterCommit,
        });
      },
    };
  }

  /**
   * Fall back to the same view a cold open of this address would choose.
   * A folder can name any offered tab in its fragment. A file heading, or a
   * bare file address, opens the default tab even after Source was in front.
   *
   * @param {HTMLElement | null} host
   * @param {{ path: string, query?: string, fragment?: string } | null} target
   */
  function destinationView(host, target) {
    if (!host) {
      return null;
    }
    const buttons = /** @type {NodeListOf<HTMLElement>} */ (
      host.querySelectorAll(":scope > .tab-bar > .tab-btn[data-tab]")
    );
    if (host.querySelector(".folder-header")) {
      const offered = Array.from(buttons, (button) => button.dataset.tab ?? "");
      return window.MetabrowserSourceLineAnchors?.preferredView(target, offered) ?? null;
    }
    const fallback = Array.from(buttons).find((button) => button.dataset.defaultView);
    return (fallback ?? buttons[0])?.dataset.tab ?? null;
  }

  /**
   * Resume a retained file surface via `store.resumeFile` (moved out of startup
   * `app.js` into this on-demand bundle; any retained file surface was created
   * after `view-composition.js` loaded).
   *
   * @param {{
   *   store: MetabrowserSurfaceStore | null,
   *   entry: SurfaceEntry | null,
   *   mode: "clean" | "304",
   *   preview: HTMLElement,
   *   path: string,
   *   claim: number,
   *   refreshMounted: boolean,
   *   active: boolean,
   *   needsRevalidate: boolean,
   *   cached: unknown,
   *   etag: string | null,
   *   preferredViewId: string | undefined,
   *   target: { path: string, query?: string, fragment?: string } | null,
   *   isCurrent: () => boolean,
   *   onClearLoadingTimer: () => void,
   *   onCanonicalizePath: (path: string, isFolder: boolean) => void,
   *   onAfterResume: () => void,
   * }} options
   * @returns {boolean}
   */
  function resumeRetainedFile(options) {
    if (!options.store || !options.entry) {
      return false;
    }
    const view = options.preferredViewId ?? destinationView(options.entry.host, options.target);
    if (view && view !== options.entry.activeViewId) {
      // Stage the addressed view from the cached envelope. Its renderer and
      // anchor handlers must be ready before the fragment is delivered, and
      // the previous view must not resume listeners or restore its scroll.
      return false;
    }
    return Boolean(
      options.store.resumeFile(options.entry, {
        mode: options.mode,
        preview: options.preview,
        claim: options.claim,
        refreshMounted: options.refreshMounted,
        active: options.active,
        needsRevalidate: options.needsRevalidate,
        cached: Boolean(options.cached),
        etag: options.etag,
        hasFragment: Boolean(options.target?.fragment || window.location.hash),
        isCurrent: options.isCurrent,
        onBeforeResume: () => {
          options.onClearLoadingTimer();
          options.onCanonicalizePath(options.path, options.entry?.kind === "folder");
          options.preview.dataset.scrollAddress = window.location.pathname;
        },
        onAfterResume: options.onAfterResume,
      }),
    );
  }

  /**
   * Update the active surface entry's raw payload byte accounting after an
   * in-place text chunk append (C6).
   *
   * @param {Element | Document | null | undefined} host
   * @param {unknown} appendedContent
   */
  function recordChunkGrowth(host, appendedContent) {
    const bytes = typeof appendedContent === "string" ? appendedContent.length * 2 : 0;
    if (bytes > 0 && typeof HTMLElement !== "undefined" && host instanceof HTMLElement) {
      const store =
        /** @type {{ updateEntryMeta?: (h: Element, p: { deltaRawPayloadBytes: number }) => unknown } | null} */ (
          /** @type {unknown} */ (window.MetabrowserSurfaceStore?.shell?.())
        );
      store?.updateEntryMeta?.(host, { deltaRawPayloadBytes: bytes });
    }
  }

  /**
   * Build the file/folder view header HTML and select the initial active view.
   *
   * @param {{
   *   data: Record<string, any>,
   *   composition: MetabrowserPublicPreparedViewComposition,
   *   refreshingFolder: boolean,
   *   activePreviewView: string | undefined,
   *   builders: Readonly<MetabrowserViewHeaderBuilders>,
   * }} options
   */
  function buildFileHeader(options) {
    const { data, composition, refreshingFolder, activePreviewView, builders } = options;
    let html = "";
    if (data.kind === "folder") {
      const folderData =
        /** @type {Parameters<Window["metabrowser"]["folderContext"]["seed"]>[1]} */ (data);
      html = builders.renderFolderHeader(folderData);
      window.metabrowser?.folderContext?.seed(data.path, folderData);
    } else {
      html = builders.renderFileHeader(/** @type {MetabrowserViewHeaderFile} */ (data));
    }
    const initialActiveView =
      (refreshingFolder
        ? composition.views.find(({ view }) => view.id === activePreviewView)?.view
        : undefined) ?? composition.initialView;
    return { html, initialActiveView };
  }

  /**
   * Prepare a file/folder render context and views, attempting an in-place folder
   * refresh when the same folder is already mounted.
   *
   * @param {{
   *   data: Record<string, any>,
   *   preview: HTMLElement,
   *   preferredViewId: string | undefined,
   *   refreshMounted: boolean,
   *   store: MetabrowserSurfaceStore | null,
   *   activePreviewRoot: (preview: HTMLElement | null) => HTMLElement | null,
   *   measureAsync: <T>(name: string, fn: () => Promise<T>, meta?: Record<string, unknown>) => Promise<T>,
   *   isCurrent: () => boolean,
   *   onCommit?: () => void,
   * }} options
   */
  async function prepareFileRender(options) {
    const { data, preview } = options;
    const kind = data.kind || data.type || "unknown";
    const ctx = {
      path: data.path,
      kind,
      ext: data.ext,
      size: data.size,
      frontmatter: data.frontmatter || {},
      body: typeof data.content === "string" ? data.content : data.body || "",
      raw: data,
      fetchPluginData: window.metabrowser ? window.metabrowser.fetchPluginData : null,
    };
    const composition = await prepare({
      kind,
      views: Array.isArray(data.views) ? data.views : [],
      get preferredViewId() {
        return options.preferredViewId;
      },
      ensureKindAssets(k) {
        return options.measureAsync(
          "fileNavigation:assets",
          () => window.metabrowser.ensureKindAssets(k),
          { kind: k },
        );
      },
      getRegisteredView(k, viewId) {
        return window.metabrowser.getRegisteredView(k, viewId);
      },
      isCurrent: options.isCurrent,
    });
    if (composition.status === "cancelled") {
      return { status: /** @type {"cancelled"} */ ("cancelled") };
    }
    const activeHost = options.activePreviewRoot(preview);
    const refreshingFolder = Boolean(
      options.refreshMounted &&
        kind === "folder" &&
        activeHost &&
        (activeHost.dataset.renderedPath ?? preview.dataset.renderedPath) === data.path,
    );
    if (refreshingFolder) {
      const outcome = await tryRefreshFolder({
        host: activeHost,
        views: composition.views,
        ctx,
        data,
        isCurrent: options.isCurrent,
        store: options.store,
        onCommit: options.onCommit,
      });
      if (outcome !== "rebuild") {
        return {
          status: /** @type {"refreshed" | "cancelled"} */ (
            outcome === "refreshed" ? "refreshed" : "cancelled"
          ),
        };
      }
    }
    return {
      status: /** @type {"ready"} */ ("ready"),
      kind,
      ctx,
      composition,
      refreshingFolder,
    };
  }

  /**
   * Check whether an in-flight text chunk load still owns `#preview-pane`.
   *
   * @param {{
   *   cached: Record<string, unknown>,
   *   cachedForPath: Record<string, unknown> | undefined,
   *   claim: number | null,
   *   currentPath: string | null,
   *   isClaimCurrent: (claim: number) => boolean,
   *   path: string,
   * }} options
   */
  function textChunkRequestOwnsPreview(options) {
    const sourceAppend = window.MetabrowserSourceAppend;
    if (sourceAppend) {
      return sourceAppend.requestOwnsPreview(options);
    }
    return (
      options.currentPath === options.path &&
      options.claim !== null &&
      options.isClaimCurrent(options.claim) &&
      options.cachedForPath === options.cached
    );
  }

  /** @param {HTMLElement} host @param {string} [detail] */
  function showTextChunkLoadError(host, detail) {
    const rows = [
      host.querySelector(".metabrowser-source-truncation-warning"),
      host.querySelector(".metabrowser-source-more-footer"),
    ].filter(Boolean);
    if (rows.length === 0) {
      return;
    }
    const reason = typeof detail === "string" && detail.trim() ? detail.trim() : "";
    const esc = (/** @type {string} */ value) =>
      window.metabrowser?.escapeHtml
        ? window.metabrowser.escapeHtml(value)
        : value
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;");
    const bodyHtml = reason
      ? `<strong>Could not load more content.</strong> ${esc(reason)} Select Load more to try again.`
      : "<strong>Could not load more content.</strong> Select Load more to try again.";
    for (const row of rows) {
      if (!row) {
        continue;
      }
      const box = row.querySelector(".notice");
      if (box) {
        box.setAttribute("data-severity", "error");
        box.setAttribute("role", "alert");
        box.innerHTML = bodyHtml;
      } else {
        row.setAttribute("role", "alert");
        row.innerHTML = bodyHtml;
      }
    }
  }

  /**
   * Subscribe the active folder header summary strip to live `folderContext` updates.
   *
   * @param {{
   *   path: string,
   *   getCurrentPath: () => string | null,
   *   activePreviewRoot: (preview: HTMLElement | null) => HTMLElement | null,
   *   getBuilders: () => Readonly<MetabrowserViewHeaderBuilders>,
   * }} options
   * @returns {(() => void) | null}
   */
  function subscribeFolderHeader(options) {
    const folderContext = window.metabrowser?.folderContext;
    if (!folderContext) {
      return null;
    }
    return folderContext.subscribe(options.path, (data) => {
      if (options.getCurrentPath() !== options.path || data?.kind !== "folder") {
        return;
      }
      const summaryEl =
        options
          .activePreviewRoot(document.getElementById("preview-pane"))
          ?.querySelector(".folder-header-summary") ?? null;
      if (summaryEl) {
        const dir = data.dir && typeof data.dir === "object" ? data.dir : null;
        summaryEl.innerHTML = dir ? options.getBuilders().folderHeaderSummaryHtml(dir) : "";
      }
    });
  }

  /** @param {((host: HTMLElement, tabId: string) => void) | null} callback */
  function setOnTabSelected(callback) {
    onTabSelectedCallback = typeof callback === "function" ? callback : null;
  }

  /**
   * @typedef {{
   *   views: MetabrowserPublicPreparedViewComposition["views"],
   *   context: {current: MetabrowserPublicRenderContext},
   * }} InstalledViews
   */
  /** @type {WeakMap<HTMLElement, InstalledViews>} */
  const installedViews = new WeakMap();

  /**
   * @param {HTMLElement} host
   * @param {InstalledViews} installed
   * @param {Array<() => void>} disposers
   */
  function retain(host, installed, disposers) {
    installedViews.set(host, installed);
    disposers.push(() => {
      if (installedViews.get(host) === installed) {
        installedViews.delete(host);
      }
    });
  }

  /**
   * Check the tab descriptors and every mounted view before reusing the layout.
   * A lazy view uses the retained context when its mount eventually starts.
   *
   * @param {HTMLElement} host
   * @param {MetabrowserPublicPreparedViewComposition["views"]} views
   * @param {MetabrowserPublicRenderContext} context
   * @param {() => boolean} isCurrent
   */
  async function refresh(host, views, context, isCurrent) {
    const installed = installedViews.get(host);
    if (
      !installed ||
      views.length !== installed.views.length ||
      !views.every(({ renderer, view }, index) => {
        const before = installed.views[index];
        return (
          renderer === before.renderer &&
          Object.keys(view).length === Object.keys(before.view).length &&
          Object.entries(view).every(
            ([key, value]) =>
              Object.hasOwn(before.view, key) && Object.is(Reflect.get(before.view, key), value),
          )
        );
      })
    ) {
      return false;
    }
    const active = host.querySelector(':scope > [data-active-view="true"]');
    if (!(active instanceof HTMLElement) || !refreshers.has(active)) {
      return false;
    }
    /** @type {Array<NonNullable<MetabrowserPublicViewRenderHandle["refresh"]>>} */
    const mounted = [];
    for (const container of host.querySelectorAll(":scope > [data-plugin-view]")) {
      if (
        !(container instanceof HTMLElement) ||
        typeof container._metabrowserMount === "function"
      ) {
        continue;
      }
      const reread = refreshers.get(container);
      if (reread === undefined) {
        return false;
      }
      mounted.push(reread);
    }
    if (!isCurrent()) {
      return false;
    }
    installed.context.current = context;
    const standingRefresh =
      (context.path || "") === "" &&
      typeof window.MetabrowserObjectStore?.refreshRepoStandings === "function"
        ? window.MetabrowserObjectStore.refreshRepoStandings(host).catch(() => undefined)
        : null;
    const [outcomes] = await Promise.all([
      Promise.all(mounted.map((reread) => isCurrent() && reread(context))),
      standingRefresh,
    ]);
    return isCurrent() && outcomes.every((outcome) => outcome === true);
  }

  /**
   * Mount one registered renderer and bind its handle to a staged or active
   * lifecycle. A cancellation owns a late async handle, while a render failure
   * produces the shell's deterministic accessible error state.
   *
   * @param {HTMLElement} container
   * @param {MetabrowserPublicViewSpec} renderer
   * @param {MetabrowserPublicRenderContext} context
   * @param {Array<() => void>} disposers
   * @param {{
   *   afterMount?: (container: HTMLElement) => void,
   *   onError?: (error: unknown) => void,
   *   renderError?: (container: HTMLElement, error: unknown) => void,
   * }=} options
   * @returns {Promise<"mounted" | "cancelled" | "error">}
   */
  async function mount(container, renderer, context, disposers, options = {}) {
    /** @type {{disposed: boolean, handle: MetabrowserPublicViewRenderHandle | null}} */
    const record = { disposed: false, handle: null };
    disposers.push(() => {
      if (record.disposed) {
        return;
      }
      record.disposed = true;
      cancelHighlightsWithin(container);
      refreshers.delete(container);
      mountedHandles.delete(container);
      // The net runs before the view's own dispose, which may take its DOM, and the keys
      // attached inside it, out of the container. Detaching twice is harmless.
      releaseShortcutsWithin(container);
      if (typeof record.handle?.dispose === "function") {
        record.handle.dispose();
      }
      if (typeof renderer.dispose === "function") {
        renderer.dispose(container);
      }
    });
    try {
      const rendered = await Promise.resolve(renderer.render(container, context));
      const handle =
        rendered && typeof rendered === "object"
          ? /** @type {MetabrowserPublicViewRenderHandle} */ (rendered)
          : null;
      if (record.disposed) {
        // Rendered after the net ran: it is cast again over what this render attached.
        releaseShortcutsWithin(container);
        handle?.dispose?.();
        return "cancelled";
      }
      record.handle = handle;
      if (handle) {
        mountedHandles.set(container, handle);
      }
      if (handle?.ready) {
        await handle.ready;
      }
      if (record.disposed) {
        mountedHandles.delete(container);
        return "cancelled";
      }
      // A9: Propagate metadata from lazily mounted tabs (e.g., clicking Rendered after Source)
      // onto the owning surface entry matched by `host` across active, suspended, and staged
      // entries (or onto `__metabrowserPendingSurface` before surface-store.js loads), and
      // mark the host's cached DOM weight dirty after async mount finishes.
      const host = container.parentElement;
      if (host) {
        const store = window.MetabrowserSurfaceStore?.shell();
        const deps =
          handle && (handle.dependentPaths instanceof Set || Array.isArray(handle.dependentPaths))
            ? handle.dependentPaths
            : null;
        const preferDetached = Boolean(handle && handle.preferDetached === true);
        if (store && typeof store.updateEntryMeta === "function") {
          store.updateEntryMeta(host, {
            ...(preferDetached ? { preferDetached: true } : {}),
            ...(deps ? { dependentPaths: deps } : {}),
          });
          if (record.disposed) {
            mountedHandles.delete(container);
            return "cancelled";
          }
        } else if (handle && (preferDetached || deps)) {
          if (store) {
            const activeEntry = store.active();
            if (activeEntry && activeEntry.host === host) {
              if (preferDetached) {
                activeEntry.preferDetached = true;
              }
              if (deps) {
                activeEntry.validator.dependentPaths ??= new Set();
                for (const dep of deps) {
                  if (typeof dep === "string" && dep) {
                    activeEntry.validator.dependentPaths.add(dep);
                  }
                }
              }
            }
          } else if (window.__metabrowserPendingSurface?.host === host) {
            const pending = window.__metabrowserPendingSurface;
            if (preferDetached) {
              pending.preferDetached = true;
            }
            if (deps) {
              pending.validator ??= {};
              const merged =
                pending.validator.dependentPaths instanceof Set
                  ? pending.validator.dependentPaths
                  : new Set(
                      Array.isArray(pending.validator.dependentPaths)
                        ? pending.validator.dependentPaths
                        : [],
                    );
              for (const dep of deps) {
                if (typeof dep === "string" && dep) {
                  merged.add(dep);
                }
              }
              pending.validator.dependentPaths = merged;
            }
          }
        }
      }
      options.afterMount?.(container);
      if (typeof handle?.refresh === "function") {
        refreshers.set(container, handle.refresh.bind(handle));
      }
      // B2: If the host was suspended or the user switched away from this view tab
      // while async render() or handle.ready was in flight, immediately suspend the
      // settled handle so listeners, observers, canvases, and print theme holds never
      // leak inside a suspended host or hidden tab.
      if (handle) {
        const hostState =
          host && typeof host === "object" && "dataset" in host
            ? /** @type {{ dataset?: DOMStringMap }} */ (host).dataset?.surfaceState
            : undefined;
        const hostSuspended =
          typeof hostState === "string" &&
          hostState !== "" &&
          hostState !== "active" &&
          hostState !== "staged";
        if (hostSuspended || container.classList?.contains?.("view-tab-panel-hidden")) {
          handle.suspend?.();
        }
      }
      return "mounted";
    } catch (error) {
      // A render that failed may have attached keys first, and the error state below
      // takes its DOM out of the container, past the net.
      releaseShortcutsWithin(container);
      if (record.disposed) {
        return "cancelled";
      }
      options.onError?.(error);
      if (options.renderError) {
        options.renderError(container, error);
      } else {
        container.innerHTML =
          '<div class="preview-empty" role="alert">Could not display this view. Reload the page to try again.</div>';
      }
      return "error";
    }
  }

  // A staged view is shown once the faces its text is set in have landed, at most
  // FACE_WAIT_MS later. Cold, PT Serif landed 13-30 ms after layout and, swapped in after
  // the stage was shown, moved the body 21-23 px (Chrome 152, load average 20-28).
  //
  // The faces are asked for by name, not inferred from `document.fonts.status`. A face is
  // requested only when layout reaches text set in it, and a renderer that writes its DOM
  // without yielding leaves the stage unlaid when the wait runs: the status still read
  // "loaded" there, and the face was requested 4-19 ms after the stage was shown.
  // Reading a computed style recalculates style but lays nothing out, so the
  // stage is still laid out once, after it is shown. Nor does `check()` tell: it read true
  // for PT Serif while the face was unloaded and while it loaded, so the faces are loaded
  // outright, and `load()` answers a face already there in under 0.1 ms with no frame
  // between (Chrome 152).
  const FACE_WAIT_MS = 100;
  // One element of each kind whose face decides where a document's lines break: body
  // text, headings, emphasis, and code, read from every staged document, since a later
  // document can be the first to use a face: remembering the first document's faces left
  // an all-italic document after a plain one to swap faces after it was shown (layout
  // shift 0.150). One of each, and a face the document does not use is not fetched.
  //
  // Reading them recalculates the whole stage's style, which is recalculated again once
  // it is moved into the pane: on a staged document of 2,717 elements with no frame
  // before the read, it took 33-38 ms and made the commit to its frame 69-88 ms against
  // 37-42 (Chrome 152). So once a stage has found a face missing, every face the page
  // declares is loaded at idle; then all of them are there, and no later stage reads a
  // style or waits.
  const FACE_SAMPLES = ["p", "h1, h2, h3, h4, h5, h6", "strong, b", "em, i", "code, pre", "li"];
  // The text a face is loaded for. Without it the engine loads for a space, which the
  // prose stack's first family, a local face for quotation marks, does not cover either,
  // and a face split by unicode-range is chosen by the characters it is for.
  const FACE_SAMPLE_TEXT = "Aa";
  let declaredFacesQueued = false;

  /** @param {FontFaceSet} fonts Load, at idle, every declared face not yet asked for. */
  function loadDeclaredFaces(fonts) {
    if (declaredFacesQueued) {
      return;
    }
    declaredFacesQueued = true;
    const run = () => {
      declaredFacesQueued = false;
      for (const face of fonts) {
        if (face.status === "unloaded") {
          face.load().catch(() => {});
        }
      }
    };
    // Idle work goes through the SDK's one helper, which waits for the first view to
    // settle and input to pause where the engine has no idle callback (WebKit).
    const whenIdle = window.metabrowser?.whenIdle;
    if (typeof whenIdle === "function") {
      whenIdle(run, { timeout: 2000 });
    } else {
      setTimeout(run, 1000);
    }
  }

  /**
   * Wait, briefly, for the faces a staged document's text is set in.
   *
   * @param {Element | null | undefined} root
   * @returns {Promise<void> | null} `null` when every face the page declares is there.
   */
  function settleFaces(root) {
    const fonts = typeof document === "undefined" ? undefined : document.fonts;
    if (!root || typeof fonts?.load !== "function") {
      return null;
    }
    // A face that failed to load is as settled as one that loaded.
    if (
      Array.from(fonts, (face) => face.status).every(
        (status) => status === "loaded" || status === "error",
      )
    ) {
      return null;
    }
    /** @type {Set<string>} */
    const wanted = new Set();
    for (const element of [root, ...FACE_SAMPLES.map((selector) => root.querySelector(selector))]) {
      if (element) {
        const style = getComputedStyle(element);
        // The size in the `font` shorthand chooses no face; the family list, weight, and
        // style do.
        wanted.add(`${style.fontStyle} ${style.fontWeight} 16px ${style.fontFamily}`);
      }
    }
    loadDeclaredFaces(fonts);
    /** @type {ReturnType<typeof setTimeout> | undefined} */
    let timer;
    const capped = new Promise((resolve) => {
      timer = setTimeout(resolve, FACE_WAIT_MS);
    });
    const landed = Promise.all(
      Array.from(wanted, (font) => {
        try {
          // A face that fails to load, or a family this engine cannot parse back, is
          // not one to wait for.
          return fonts.load(font, FACE_SAMPLE_TEXT).catch(() => []);
        } catch {
          return [];
        }
      }),
    );
    return Promise.race([landed, capped]).then(() => {
      clearTimeout(timer);
    });
  }

  // ── View tabs ─────────────────────────────────────────────────
  //
  // A file's views share one tab bar, drawn with the views as its siblings, in the
  // preview pane or in the stage a file waits in while it holds its first paint
  // (app.js, renderFile). A stage sits inside the pane, so everything here reaches a
  // host's own children only: a tab chosen in the pane is not a staged file's, unless
  // the stage is the same file's.

  /**
   * The stage of `path` in `pane`, while the pane holds that file's first paint. Its bar
   * is drawn and takes a choice, and its commit brings the chosen view to the front.
   *
   * @param {HTMLElement} pane
   * @param {string | undefined} path
   * @returns {HTMLElement | null}
   */
  function stagedFile(pane, path) {
    const stage = /** @type {HTMLElement | null} */ (
      pane.querySelector(
        ':scope > .preview-file-stage, :scope > .preview-surface-host[data-surface-state="staged"]',
      )
    );
    return stage && path !== undefined && stage.dataset.renderedPath === path ? stage : null;
  }

  /**
   * Mirror active-view metadata from an active `.preview-surface-host` onto
   * `#preview-pane` and sync the surface store entry or pending bootstrap record.
   *
   * @param {HTMLElement} host
   * @param {string | null} viewId
   */
  function mirrorActiveHostToPane(host, viewId) {
    /** @type {Record<string, string | null>} */
    const paneAttrs = {
      activeView: viewId ?? null,
      printable: host.dataset.printable ?? "false",
      printProfile: host.dataset.printProfile ?? "plain",
      renderRuntime: host.dataset.renderRuntime ?? null,
      kpressEnabled: host.dataset.kpressEnabled ?? null,
    };
    if (host.dataset.renderedPath !== undefined) {
      paneAttrs.renderedPath = host.dataset.renderedPath;
    }
    const store = window.MetabrowserSurfaceStore?.shell();
    if (store && store.active()?.host === host) {
      store.updateActivePaneAttrs(paneAttrs, viewId ?? null);
      return;
    }
    const pane = previewPaneOf(host);
    if (pane && pane !== host) {
      for (const [key, value] of Object.entries(paneAttrs)) {
        if (typeof value === "string") {
          pane.dataset[key] = value;
        } else {
          delete pane.dataset[key];
        }
      }
    }
    const pending = window.__metabrowserPendingSurface;
    if (pending && pending.host === host) {
      pending.activeViewId = viewId ?? null;
      pending.paneAttrs = { ...(pending.paneAttrs ?? {}), ...paneAttrs };
    }
  }

  /**
   * Say which of a host's views is in front, and the print state that follows from it.
   * The print stylesheet reads that state from the pane: the active view prints when it
   * is printable, and otherwise the page prints a line saying it is not. Printing itself
   * is the browser's: Command-P (Control-P elsewhere), the app's File > Print, and a
   * rendered document's print button (builtin_plugins/markdown/print-indicator.js) all
   * print through it, so no shell control or command stands in front of it.
   *
   * @param {HTMLElement} host The active preview host, preview pane, or a stage.
   * @param {string | null | undefined} viewId
   */
  function setActiveView(host, viewId) {
    /** @type {HTMLElement | null} */
    let active = null;
    for (const content of /** @type {NodeListOf<HTMLElement>} */ (
      host.querySelectorAll(":scope > [data-tab-content]")
    )) {
      const isActive = !!viewId && content.dataset.tabContent === viewId;
      window.MetabrowserViewState.setActive(content, isActive);
      if (isActive) {
        active = content;
      }
    }
    if (!active || !viewId) {
      delete host.dataset.activeView;
      host.dataset.printable = "false";
      host.dataset.printProfile = "plain";
      delete host.dataset.renderRuntime;
      delete host.dataset.kpressEnabled;
      if (isActivePreviewHost(host)) {
        mirrorActiveHostToPane(host, null);
      }
      return;
    }
    const printable = active.dataset.printable;
    host.dataset.activeView = viewId;
    host.dataset.printable = printable === "true" || printable === "1" ? "true" : "false";
    host.dataset.printProfile = active.dataset.printProfile || "plain";
    if (active.dataset.renderRuntime) {
      host.dataset.renderRuntime = active.dataset.renderRuntime;
    } else {
      delete host.dataset.renderRuntime;
    }
    if (active.dataset.kpressEnabled) {
      host.dataset.kpressEnabled = active.dataset.kpressEnabled;
    } else {
      delete host.dataset.kpressEnabled;
    }
    if (isActivePreviewHost(host)) {
      mirrorActiveHostToPane(host, viewId);
    }
  }

  /**
   * Select one tab of a view tab bar: mark its button, show its content, mount a view not
   * shown before, and say which view is active. The tab's click, its letter key, and the
   * shell's showPreviewTab share this path, and none of them moves focus. Reports whether
   * the bar has that tab.
   *
   * A staged bar takes the choice as the pane's does, and its commit reads the view in
   * front from the stage, so a tab chosen while a file holds its first paint is the one
   * that comes up (mb-s588). A tab chosen in the pane while the same file is staged
   * again, as Load more's render is, is chosen in that stage too.
   *
   * @param {HTMLElement} bar
   * @param {string} tabId
   */
  function selectTab(bar, tabId) {
    const host = bar.parentElement;
    let found = false;
    for (const button of /** @type {NodeListOf<HTMLElement>} */ (
      bar.querySelectorAll(".tab-btn")
    )) {
      const on = button.dataset.tab === tabId;
      button.classList.toggle("active", on);
      button.setAttribute("aria-selected", on ? "true" : "false");
      found ||= on;
    }
    if (!host || !found) {
      return false;
    }
    /** @type {HTMLElement | null} */
    let chosen = null;
    let chosenWasHidden = false;
    /** @type {HTMLElement[]} */
    const outgoing = [];
    const panels = /** @type {NodeListOf<HTMLElement>} */ (
      host.querySelectorAll(":scope > [data-tab-content]")
    );
    // D7: Suspend outgoing visible view handles BEFORE toggling `.view-tab-panel-hidden`
    // (`display: none !important`) so views like `table-view.js` snapshot live
    // `scroller.scrollTop` and `scroller.clientWidth` while still laid out.
    for (const content of panels) {
      const wasHidden = content.classList.contains("view-tab-panel-hidden");
      const on = content.dataset.tabContent === tabId;
      if (!on && !wasHidden) {
        outgoing.push(content);
      }
    }
    for (const content of outgoing) {
      mountedHandles.get(content)?.suspend?.();
    }
    for (const content of panels) {
      const wasHidden = content.classList.contains("view-tab-panel-hidden");
      const on = content.dataset.tabContent === tabId;
      content.classList.toggle("view-tab-panel-hidden", !on);
      content.inert = !on;
      if (on) {
        content.removeAttribute("aria-hidden");
        chosen = content;
        chosenWasHidden = wasHidden;
      } else {
        content.setAttribute("aria-hidden", "true");
      }
    }
    const inPane = isActivePreviewHost(host);
    const isStaged =
      host.classList.contains("preview-file-stage") || host.dataset?.surfaceState === "staged";
    if (inPane || isStaged) {
      setActiveView(host, tabId);
    }
    const mountChosen = chosen?._metabrowserMount;
    if (chosen && typeof mountChosen === "function") {
      chosen._metabrowserMount = null;
      mountChosen();
    } else if (chosen && chosenWasHidden && host.dataset?.surfaceState !== "suspended") {
      mountedHandles.get(chosen)?.resume?.();
    }
    const pane = inPane ? previewPaneOf(host) : null;
    const again = pane
      ? stagedFile(pane, host.dataset.renderedPath ?? pane.dataset.renderedPath)
      : null;
    const againBar = /** @type {HTMLElement | null} */ (again?.querySelector(":scope > .tab-bar"));
    if (againBar) {
      selectTab(againBar, tabId);
    }
    if (inPane) {
      onTabSelectedCallback?.(host, tabId);
    }
    return true;
  }

  /** @type {WeakSet<Document | Element>} */
  const scheduledHighlightRoots = new WeakSet();
  /** @type {Map<Element, { controller: AbortController, source: string, generation: number }>} */
  const inFlightHighlights = new Map();
  /** @type {WeakMap<Element, number>} */
  const highlightElementGenerations = new WeakMap();
  /** @type {WeakMap<Element, string>} */
  const skippedHighlightSources = new WeakMap();
  const VALID_HIGHLIGHT_LANGUAGE_RE = /^[A-Za-z0-9_+-]+$/;

  /**
   * Abort any off-main-thread syntax highlights targeting elements inside a
   * disposed container (or elements already disconnected from the document).
   *
   * @param {ParentNode | null | undefined} container
   */
  function cancelHighlightsWithin(container) {
    for (const [el, entry] of inFlightHighlights) {
      if (!el.isConnected || container?.contains(el)) {
        inFlightHighlights.delete(el);
        entry.controller.abort();
      }
    }
  }

  /**
   * Notify the surface store after an element's DOM weight changes from highlighting.
   *
   * @param {Element} el
   */
  function notifySurfaceHostHighlighted(el) {
    const surfaceHost = el.closest?.(".preview-surface-host");
    if (surfaceHost instanceof HTMLElement) {
      window.MetabrowserSurfaceStore?.shell?.()?.updateEntryMeta?.(surfaceHost, {});
    }
  }

  /**
   * Highlight a single large code element off the main thread via the shared
   * classic syntax worker, guarding against stale navigation, disposal, or
   * concurrent Load more appends before writing back to the DOM.
   *
   * @param {Element} el
   * @param {Document | Element} root
   * @param {string} source
   * @param {NonNullable<Window["MetabrowserSyntaxWorker"]>} syntaxWorker
   */
  function highlightElementInWorker(el, root, source, syntaxWorker) {
    const existing = inFlightHighlights.get(el);
    if (existing) {
      if (existing.source === source) {
        return;
      }
      inFlightHighlights.delete(el);
      existing.controller.abort();
    }
    const generation = (highlightElementGenerations.get(el) ?? 0) + 1;
    highlightElementGenerations.set(el, generation);
    const controller = new AbortController();
    const entry = { controller, source, generation };
    inFlightHighlights.set(el, entry);
    const classNames = `${el.className || ""} ${el.parentElement?.className || ""}`;

    /** @returns {boolean} */
    function isStillEligible() {
      const htmlEl = /** @type {HTMLElement} */ (el);
      return (
        !controller.signal.aborted &&
        el.isConnected &&
        (root === document || root.isConnected) &&
        !el.classList.contains("hljs") &&
        htmlEl.dataset?.highlighted !== "yes" &&
        highlightElementGenerations.get(el) === generation
      );
    }

    void syntaxWorker.highlightHtml(source, classNames, { signal: controller.signal }).then(
      (outcome) => {
        if (inFlightHighlights.get(el) === entry) {
          inFlightHighlights.delete(el);
        }
        if (!isStillEligible()) {
          return;
        }
        const currentText = el.textContent ?? "";
        if (currentText !== source) {
          // Concurrent Load more appended text while the worker was in-flight:
          // re-highlight the updated content instead of leaving it permanently plain.
          if (syntaxWorker.shouldUseWorker(currentText)) {
            highlightElementInWorker(el, root, currentText, syntaxWorker);
          }
          return;
        }
        if (outcome && outcome.ok === true && typeof outcome.html === "string") {
          const htmlEl = /** @type {HTMLElement} */ (el);
          htmlEl.innerHTML = outcome.html;
          if (htmlEl.dataset) {
            htmlEl.dataset.highlighted = "yes";
          }
          el.classList.add("hljs");
          if (
            typeof outcome.language === "string" &&
            VALID_HIGHLIGHT_LANGUAGE_RE.test(outcome.language)
          ) {
            el.classList.add(`language-${outcome.language}`);
          }
          notifySurfaceHostHighlighted(el);
          return;
        }
        if (outcome && outcome.ok === false) {
          // Never bypass worker markup validation or re-run rejected/throwing/no-grammar
          // inputs synchronously on the main thread; memoize per source so resume() or
          // optional-asset-loaded does not repeatedly re-submit the same rejected block.
          if (
            outcome.reason !== "no_grammar" ||
            window.METABROWSER_OPTIONAL_ASSETS_SETTLED === true
          ) {
            skippedHighlightSources.set(el, source);
          }
          return;
        }
        if (typeof hljs !== "undefined") {
          hljs.highlightElement(el);
          notifySurfaceHostHighlighted(el);
        }
      },
      (error) => {
        if (inFlightHighlights.get(el) === entry) {
          inFlightHighlights.delete(el);
        }
        if (
          error &&
          typeof error === "object" &&
          "name" in error &&
          error.name === "TimeoutError"
        ) {
          skippedHighlightSources.set(el, source);
          return;
        }
        if (
          controller.signal.aborted ||
          (error && typeof error === "object" && "name" in error && error.name === "AbortError")
        ) {
          return;
        }
        if (isStillEligible() && (el.textContent ?? "") === source && typeof hljs !== "undefined") {
          hljs.highlightElement(el);
          notifySurfaceHostHighlighted(el);
        }
      },
    );
  }

  /**
   * Highlight unhighlighted code blocks under `root` when highlight.js or the
   * shared off-main-thread syntax worker is present.
   *
   * @param {Document | Element} [root]
   * @param {{ measure<T>(name: string, fn: () => T, meta?: Record<string, unknown>): T } | null} [perf]
   */
  function highlightCode(root = document, perf = null) {
    const syntaxWorker = window.MetabrowserSyntaxWorker;
    const workerAvailable = Boolean(syntaxWorker?.isAvailable?.());
    if (typeof hljs === "undefined" && !workerAvailable) {
      return;
    }
    const nodes = root.querySelectorAll("pre code:not(.hljs)");
    /** @type {Record<string, number>} */
    const meta = { blocks: nodes.length, skipped_collapsed_log_blocks: 0 };
    /** @type {Set<HTMLElement>} */
    const highlightedHosts = new Set();
    const run = () => {
      for (const el of nodes) {
        const rawLogHost = el.closest(".log-event-raw");
        if (rawLogHost && !rawLogHost.closest(".log-event.expanded")) {
          meta.skipped_collapsed_log_blocks += 1;
          continue;
        }
        if (el.closest(".metabrowser-kpress-host")) {
          meta.skipped_kpress_blocks = (meta.skipped_kpress_blocks || 0) + 1;
          continue;
        }
        if (el.closest(".source-excerpt")) {
          meta.skipped_source_excerpts = (meta.skipped_source_excerpts || 0) + 1;
          continue;
        }
        if (el.classList.contains("no-highlight")) {
          meta.skipped_no_highlight = (meta.skipped_no_highlight || 0) + 1;
          continue;
        }
        if (/** @type {HTMLElement} */ (el).dataset?.highlighted === "yes") {
          continue;
        }
        const source = el.textContent ?? "";
        if (skippedHighlightSources.get(el) === source) {
          meta.skipped_no_highlight = (meta.skipped_no_highlight || 0) + 1;
          continue;
        }
        const overLimit =
          typeof syntaxWorker?.isOverLimit === "function"
            ? syntaxWorker.isOverLimit(source)
            : source.length >
              (typeof syntaxWorker?.MAX_BYTES === "function"
                ? syntaxWorker.MAX_BYTES()
                : Number.POSITIVE_INFINITY);
        if (overLimit) {
          meta.skipped_over_limit = (meta.skipped_over_limit || 0) + 1;
          continue;
        }
        if (workerAvailable && syntaxWorker?.shouldUseWorker(source)) {
          meta.worker_blocks = (meta.worker_blocks || 0) + 1;
          highlightElementInWorker(el, root, source, syntaxWorker);
          continue;
        }
        if (typeof hljs === "undefined") {
          continue;
        }
        hljs.highlightElement(el);
        const surfaceHost = el.closest?.(".preview-surface-host");
        if (surfaceHost instanceof HTMLElement) {
          highlightedHosts.add(surfaceHost);
        }
      }
      if (highlightedHosts.size > 0) {
        const store = window.MetabrowserSurfaceStore?.shell?.();
        for (const surfaceHost of highlightedHosts) {
          store?.updateEntryMeta?.(surfaceHost, {});
        }
      }
    };
    if (perf && typeof perf.measure === "function") {
      return perf.measure("highlightCode", run, meta);
    }
    return run();
  }

  /**
   * Schedule optional syntax work after the next browser paint.
   *
   * @param {Document | Element} [root]
   * @param {{ measure<T>(name: string, fn: () => T, meta?: Record<string, unknown>): T } | null} [perf]
   */
  function scheduleHighlightCode(root = document, perf = null) {
    if (scheduledHighlightRoots.has(root)) {
      return;
    }
    scheduledHighlightRoots.add(root);
    const afterFrame = () => {
      setTimeout(() => {
        scheduledHighlightRoots.delete(root);
        if (root !== document && !root.isConnected) {
          return;
        }
        highlightCode(root, perf);
      }, 0);
    };
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(afterFrame);
    } else {
      afterFrame();
    }
  }

  /**
   * Give every view tab under `root` its click. The shell binds a staged file's bar before
   * its first view mounts, so the bar takes a choice through the hold that follows.
   *
   * @param {ParentNode} root
   */
  function bindTabs(root) {
    for (const button of /** @type {NodeListOf<HTMLElement>} */ (
      root.querySelectorAll(".tab-btn")
    )) {
      button.addEventListener("click", () => {
        const bar = /** @type {HTMLElement | null} */ (button.closest(".tab-bar"));
        if (bar && button.dataset.tab) {
          selectTab(bar, button.dataset.tab);
        }
      });
    }
  }

  // `metabrowser.capabilities()` and `metabrowser.host` (types.d.ts). They are here, not
  // in the eager plugin-sdk.js, because only a view reads them and every view mounts
  // through this bundle: the startup-script budget (performance-budgets.toml) had no room.
  /** @returns {string[]} */
  function hostActions() {
    const actions = window.metabrowserHost?.actions;
    return Array.isArray(actions) ? actions.filter((a) => typeof a === "string" && a !== "") : [];
  }

  const sdk = window.metabrowser;
  if (sdk) {
    sdk.capabilities = function capabilities() {
      const block = window.METABROWSER_SETTINGS?.CAPABILITIES;
      return Object.freeze({
        activeContent: block?.active_content === true,
        mutations: block?.mutations === true,
      });
    };
    sdk.host = Object.freeze({
      actions: hostActions,
      /** @param {string} action */
      supports: (action) => hostActions().includes(action),
    });
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("metabrowser:view-print-state", () => {
      const preview = document.getElementById("preview-pane");
      if (!preview?.dataset.activeView) {
        return;
      }
      const rt = window.MetabrowserSurfaceStore;
      const root =
        typeof rt?.activePreviewRoot === "function"
          ? rt.activePreviewRoot(preview)
          : /** @type {HTMLElement | null} */ (
              Array.from(preview.children ?? []).find(
                (el) =>
                  el.classList?.contains("preview-surface-host") &&
                  /** @type {HTMLElement} */ (el).dataset?.surfaceState === "active",
              ) ?? preview
            );
      if (root) {
        setActiveView(root, preview.dataset.activeView);
      }
    });
  }

  window.MetabrowserViewComposition = Object.freeze({
    FACE_WAIT_MS,
    beginFileStage,
    bindTabs,
    buildFileHeader,
    collectSurfaceMeta,
    commitFileSurface,
    createLifecycle,
    createStage,
    disposePendingSurface,
    emptyViewsHtml,
    estimateRawPayloadBytes,
    highlightCode,
    isActivePreviewHost,
    mount,
    prepare,
    prepareFileRender,
    recordChunkGrowth,
    refresh,
    renderTabs,
    resume,
    destinationView,
    resumeRetainedFile,
    retain,
    scheduleHighlightCode,
    selectTab,
    setActiveView,
    setOnTabSelected,
    settleFaces,
    showTextChunkLoadError,
    stagedFile,
    subscribeFolderHeader,
    suspend,
    textChunkRequestOwnsPreview,
    tryRefreshFolder,
  });
})();
