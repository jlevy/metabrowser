// The issues list and issue detail page routes and host.
//
// `/issues` (with optional `?state=open|closed|all`) and `/issue/<n>` are the issues
// address space. Loaded on demand as the `issue-route` bundle so folder pages pay zero
// eager startup bytes.

(() => {
  const ISSUE_PREFIX = "/issue/";
  // Keep aligned with view_routes._PULL_NUMBER and ISSUES_ROUTE.
  const ISSUE_NUMBER_PATTERN = /^[1-9][0-9]{0,9}$/;
  const ISSUES_PATH = "/issues";
  const ISSUE_LISTS = Object.freeze(["open", "closed", "all"]);

  /**
   * Encode an issue detail page route: `/issue/<n>`.
   *
   * @param {number} number
   * @returns {string}
   */
  function issueHref(number) {
    if (!ISSUE_NUMBER_PATTERN.test(String(number))) {
      throw new TypeError("issue route requires a positive issue number");
    }
    return `${ISSUE_PREFIX}${number}`;
  }

  /**
   * Parse an issue detail page route `/issue/<n>[/]`, or null when the location is not one.
   *
   * @param {string} pathname
   * @returns {Readonly<{number: number}> | null}
   */
  function parseIssue(pathname) {
    if (typeof pathname !== "string" || !pathname.startsWith(ISSUE_PREFIX)) {
      return null;
    }
    const segments = pathname.slice(ISSUE_PREFIX.length).split("/");
    if (segments.length === 2 && segments[1] === "") {
      segments.pop();
    }
    if (segments.length !== 1 || !ISSUE_NUMBER_PATTERN.test(segments[0])) {
      return null;
    }
    return Object.freeze({ number: Number(segments[0]) });
  }

  /**
   * Encode the issues list route: `/issues` or `/issues?state=<list>`.
   *
   * @param {string} [state]
   * @returns {string}
   */
  function issuesHref(state = "open") {
    if (!ISSUE_LISTS.includes(state)) {
      throw new TypeError("issues route requires a list of issues");
    }
    return state === "open" ? ISSUES_PATH : `${ISSUES_PATH}?state=${state}`;
  }

  /**
   * Parse the issues list route `/issues[?state=...]`, or null when the location is not it.
   *
   * @param {string} pathname
   * @param {string} [search]
   * @returns {Readonly<{state: string}> | null}
   */
  function parseIssues(pathname, search = "") {
    if (pathname !== ISSUES_PATH) {
      return null;
    }
    const state = new URLSearchParams(search).get("state");
    return Object.freeze({ state: state !== null && ISSUE_LISTS.includes(state) ? state : "open" });
  }

  /**
   * Decide what history landing on *pathname* should do. Pure.
   *
   * @param {string} pathname
   * @param {number | "list" | null} shown
   * @param {boolean} heldTarget
   * @returns {Readonly<{action: "mount", number: number} | {action: "list"}> | null}
   */
  function issueHistoryAction(pathname, shown, heldTarget) {
    if (heldTarget) {
      return null;
    }
    if (parseIssues(pathname) !== null) {
      return shown === "list" ? null : Object.freeze({ action: "list" });
    }
    const route = parseIssue(pathname);
    if (route === null) {
      return null;
    }
    return route.number === shown ? null : Object.freeze({ action: "mount", number: route.number });
  }

  /**
   * @type {{pageFor: (number: number) => unknown, listPage?: () => {applyStateFromSidebar?: (state: string) => boolean} | null} | null}
   */
  let attached = null;
  /** @type {Set<() => void>} */
  const pageListeners = new Set();
  function notifyPage() {
    for (const listener of pageListeners) {
      listener();
    }
  }

  /**
   * Canonical surface-store key for an issue-route entry key.
   *
   * @param {number | "list"} key
   * @returns {string}
   */
  function issueSurfaceKey(key) {
    return key === "list" ? "issues:list" : `issue:${key}`;
  }

  /**
   * Surface-store descriptor for an issue-route view kind and context.
   *
   * @param {string} kind
   * @param {Record<string, unknown>} context
   */
  function issueSurfaceSpec(kind, context) {
    if (kind === "issue-list") {
      return {
        key: "issues:list",
        tab: /** @type {const} */ ("issues"),
        kind: "issue-list",
        retainable: true,
        preferDetached: true,
      };
    }
    return {
      key: `issue:${Number(context.number)}`,
      tab: /** @type {const} */ ("issues"),
      kind: "issue",
      retainable: true,
      preferDetached: true,
    };
  }

  /**
   * Synchronously read the shared surface store without requesting any asset bundle.
   *
   * @param {(() => MetabrowserSurfaceStore | null) | undefined} getter
   * @returns {MetabrowserSurfaceStore | null}
   */
  function resolveSurfaceStore(getter) {
    if (typeof getter === "function") {
      return getter();
    }
    if (
      typeof document === "undefined" ||
      typeof document?.getElementById !== "function" ||
      !document.getElementById("preview-pane")
    ) {
      return null;
    }
    return window.MetabrowserSurfaceStore?.shell?.() ?? null;
  }

  /** @returns {{ sourceScope: string; trustMode: "active" | "inert" }} */
  function surfaceValidatorSnapshot() {
    const rt = window.MetabrowserSurfaceStore;
    return {
      sourceScope: rt?.fileSurfaceScope?.() ?? "",
      trustMode:
        rt?.currentTrustMode?.() ??
        (window.METABROWSER_SETTINGS?.CAPABILITIES?.active_content === true ? "active" : "inert"),
    };
  }

  /** Dispose any pre-store pending surface record cleanly before replacing it. */
  function disposePendingSurface() {
    const pending = window.__metabrowserPendingSurface;
    if (!pending) {
      return;
    }
    window.__metabrowserPendingSurface = null;
    try {
      pending.lifecycle?.dispose?.();
    } catch (error) {
      console.error("metabrowser: pending surface dispose error", error);
    }
    if (Array.isArray(pending.disposers)) {
      for (const fn of pending.disposers.splice(0)) {
        try {
          fn();
        } catch (error) {
          console.error("metabrowser: pending surface disposer error", error);
        }
      }
    }
    pending.host?.remove?.();
  }

  /**
   * Host lifecycle callbacks bound to view handles returned by `createViewMount`.
   *
   * @type {WeakMap<object, { onSuspend: () => void; onDispose: () => void }>}
   */
  const hostSurfaceHooks = new WeakMap();

  /**
   * The shell's host for `/issues` and `/issue/<n>`. Pure state machine over injected
   * claim, mount, and history callbacks.
   *
   * @template {{
   *   activate?: () => void,
   *   applyStateFromSidebar?: (state: string) => boolean,
   *   flush?: () => void,
   *   ready?: Promise<void>,
   *   cancelPending?: () => void,
   *   suspend?: () => void,
   *   resume?: (ctx?: Record<string, unknown>) => void,
   *   trim?: () => boolean,
   *   queryChanged?: () => boolean,
   *   dispose?: () => void,
   * }} Handle
   * @param {{
   *   claim: () => number,
   *   isCurrent: (claim: number) => boolean,
   *   mount: (claim: number, route: Readonly<{number: number}>, open: (route: {number: number, replace?: boolean}) => Promise<{status: string}>) => Promise<Handle | null | undefined>,
   *   mountList: (claim: number) => Promise<Handle | null | undefined>,
   *   pathname: () => string,
   *   pushHref: (href: string) => void,
   *   replaceHref: (href: string) => void,
   *   getSurfaceStore?: () => MetabrowserSurfaceStore | null,
   * }} deps
   */
  function createIssuePageHost(deps) {
    /** @type {{claim: number, number: number | "list", handle: Handle | null, ready: boolean, opening?: Promise<{status: "opened" | "cancelled"}>} | null} */
    let active = null;
    /** @type {Map<string, Handle>} */
    const retainedHandles = new Map();
    const getStore = () => resolveSurfaceStore(deps.getSurfaceStore);

    function shown() {
      return active !== null &&
        active.handle !== null &&
        active.ready &&
        deps.isCurrent(active.claim)
        ? active
        : null;
    }

    /**
     * @param {typeof active} held
     * @returns {boolean}
     */
    function isStoreManaged(held) {
      if (!held?.handle || !held.ready) {
        return false;
      }
      const store = getStore();
      if (!store) {
        return false;
      }
      const surfaceKey = issueSurfaceKey(held.number);
      return retainedHandles.get(surfaceKey) === held.handle && store.acquire(surfaceKey) !== null;
    }

    function dispose() {
      const prev = active;
      active = null;
      notifyPage();
      if (!prev?.handle) {
        return;
      }
      const store = getStore();
      const surfaceKey = issueSurfaceKey(prev.number);
      if (store && retainedHandles.get(surfaceKey) === prev.handle && store.acquire(surfaceKey)) {
        store.evict(surfaceKey);
        return;
      }
      try {
        prev.handle.dispose?.();
      } catch (error) {
        console.error("issue page dispose error:", error);
      }
    }

    /** Stop the page immediately; only an already visible page with cancelPending may stay inert.
     * @returns {(() => void) | null}
     */
    function release() {
      const prev = active;
      active = null;
      notifyPage();
      if (!prev?.handle) {
        return null;
      }
      // Store-managed ready surfaces remain mounted as handoff until the incoming surface
      // commits or resumes and suspends them cleanly.
      if (isStoreManaged(prev)) {
        return null;
      }
      const surfaceKey = issueSurfaceKey(prev.number);
      if (window.__metabrowserPendingSurface?.key === surfaceKey) {
        window.__metabrowserPendingSurface = null;
      }
      retainedHandles.delete(surfaceKey);
      if (!prev.ready || typeof prev.handle.cancelPending !== "function") {
        prev.handle.dispose?.();
        return null;
      }
      prev.handle.cancelPending();
      return () => prev.handle?.dispose?.();
    }

    /**
     * Attempt to resume a retained surface for *key* from the unified surface store.
     *
     * @param {number | "list"} key
     * @param {Readonly<{number: number}> | null} route
     * @returns {boolean}
     */
    function tryResume(key, route) {
      const store = getStore();
      if (!store) {
        return false;
      }
      const surfaceKey = issueSurfaceKey(key);
      const entry = store.acquire(surfaceKey);
      const handle = entry ? (retainedHandles.get(surfaceKey) ?? null) : null;
      if (!entry || entry.disposed || !handle || entry.validator.rerenderRequired) {
        return false;
      }
      const { sourceScope, trustMode } = surfaceValidatorSnapshot();
      if (
        (entry.validator.sourceScope && entry.validator.sourceScope !== sourceScope) ||
        entry.validator.trustMode !== trustMode
      ) {
        return false;
      }
      active?.handle?.flush?.();
      const wasAlreadyActive = store.active() === entry && !entry.lifecycleSuspended;
      const claim = deps.claim();
      if (!deps.isCurrent(claim) || entry.disposed) {
        return false;
      }
      const suppressScroll = Boolean(window.location?.hash) || Boolean(handle.queryChanged?.());
      const resumed = store.resume(surfaceKey, {
        claim,
        previewOwner: "issue",
        restoreScroll: !suppressScroll,
        suppressScrollRestore: suppressScroll,
        paneAttrs: { scrollAddress: window.location?.pathname ?? "" },
        onBeforeResume: () => {
          window.MetabrowserSurfaceStore?.clearUnmanagedHosts?.(
            typeof document !== "undefined" && typeof document?.getElementById === "function"
              ? document.getElementById("preview-pane")
              : null,
          );
        },
        routeContext: route ? { route } : {},
      });
      if (!resumed) {
        return false;
      }
      active = { claim, number: key, handle, ready: true };
      notifyPage();
      if (wasAlreadyActive || typeof handle.resume !== "function") {
        handle.activate?.();
      }
      return true;
    }

    /**
     * Claim the pane for an issue detail page or the `/issues` list and mount it.
     *
     * @param {number | "list"} number
     * @param {(claim: number) => Promise<Handle | null | undefined>} mount
     * @returns {Promise<{status: "opened" | "cancelled"}>}
     */
    async function take(number, mount) {
      active?.handle?.flush?.();
      const claim = deps.claim();
      // In the shell `deps.claim()` calls `release()`, retaining ready views with `cancelPending`
      // until handoff. Standalone hosts whose `claim()` does not call `release()` still retire
      // the previous handle cleanly here.
      if (active !== null) {
        const prev = active;
        active = null;
        if (!isStoreManaged(prev)) {
          prev.handle?.dispose?.();
        }
      }
      /** @type {{claim: number, number: number | "list", handle: Handle | null, ready: boolean, opening?: Promise<{status: "opened" | "cancelled"}>}} */
      const mine = { claim, number, handle: null, ready: false };
      active = mine;
      notifyPage();
      const handle = await mount(claim);
      if (active !== mine || !deps.isCurrent(claim)) {
        handle?.dispose?.();
        return { status: "cancelled" };
      }
      if (!handle) {
        active = null;
        notifyPage();
        return { status: "opened" };
      }
      mine.handle = handle;
      const surfaceKey = issueSurfaceKey(number);
      hostSurfaceHooks.set(handle, {
        onSuspend() {
          if (active?.handle === handle) {
            active = null;
            notifyPage();
          }
        },
        onDispose() {
          if (retainedHandles.get(surfaceKey) === handle) {
            retainedHandles.delete(surfaceKey);
          }
          if (active?.handle === handle) {
            active = null;
            notifyPage();
          }
        },
      });
      try {
        if (handle.ready) {
          await handle.ready;
        }
      } catch {
        handle.dispose?.();
        if (active === mine) {
          active = null;
          notifyPage();
        }
        return { status: "cancelled" };
      }
      if (active !== mine || !deps.isCurrent(claim)) {
        handle.dispose?.();
        return { status: "cancelled" };
      }
      mine.ready = true;
      const liveStore = getStore();
      if (
        liveStore?.acquire(surfaceKey) ||
        window.__metabrowserPendingSurface?.key === surfaceKey
      ) {
        retainedHandles.set(surfaceKey, handle);
      }
      notifyPage();
      return { status: "opened" };
    }

    /**
     * @param {{number: number, replace?: boolean}} route
     * @returns {Promise<{status: "opened" | "cancelled"}>}
     */
    async function open(route) {
      const href = issueHref(route.number);
      if (deps.pathname() !== href) {
        shown()?.handle?.flush?.();
        if (route.replace) {
          deps.replaceHref(href);
        } else {
          deps.pushHref(href);
        }
      }
      return show({ number: route.number });
    }

    /**
     * @param {Readonly<{number: number}>} route
     * @returns {Promise<{status: "opened" | "cancelled"}>}
     */
    async function show(route) {
      const current = shown();
      if (current !== null && current.number === route.number) {
        current.handle?.activate?.();
        return { status: "opened" };
      }
      if (active !== null && active.number === route.number && deps.isCurrent(active.claim)) {
        return active.opening ?? { status: "cancelled" };
      }
      if (tryResume(route.number, route)) {
        return { status: "opened" };
      }
      const opening = take(route.number, (claim) => deps.mount(claim, route, open));
      if (active?.number === route.number) {
        active.opening = opening;
      }
      return opening;
    }

    /** @returns {Promise<{status: "opened" | "cancelled"}>} */
    async function showList() {
      const current = shown();
      if (current?.number === "list") {
        current.handle?.activate?.();
        return { status: "opened" };
      }
      if (tryResume("list", null)) {
        return { status: "opened" };
      }
      return take("list", deps.mountList);
    }

    /**
     * @param {string} pathname
     * @param {boolean} heldTarget
     */
    function onHistory(pathname, heldTarget) {
      const current = shown();
      const action = issueHistoryAction(pathname, current?.number ?? null, heldTarget);
      if (action === null) {
        if (!heldTarget && current !== null && parseIssue(pathname)?.number === current.number) {
          current.handle?.activate?.();
        }
        return null;
      }
      if (action.action === "list") {
        void showList();
      } else {
        void show({ number: action.number });
      }
      return action;
    }

    const host = Object.freeze({
      dispose,
      release,
      onHistory,
      open,
      listPage: () => {
        const current = shown();
        return current !== null && current.number === "list" ? current.handle : null;
      },
      page: () => {
        const current = shown();
        return current !== null && typeof current.number === "number" ? current.handle : null;
      },
      pageFor: (/** @type {number} */ number) => {
        const current = shown();
        return current !== null && current.number === number ? current.handle : null;
      },
      show,
      showList,
      shown: () => shown()?.number ?? null,
    });
    attached = host;
    notifyPage();
    return host;
  }

  /**
   * Load and render an issue-space plugin view (`issue-list` or `issue`) into the pane.
   *
   * @param {{
   *   sdk: MetabrowserPublicSdk,
   *   isCurrent: (claim: number) => boolean,
   *   renderHtml: (html: string, claim: number) => unknown,
   *   renderNode: (node: HTMLElement, claim: number) => unknown,
   *   beginNavigation: (claim: number) => boolean,
   *   endNavigation: (claim: number) => void,
   *   stageNode: (node: HTMLElement, claim: number) => (() => void) | null,
   *   showLoadFailure: (claim: number, what: string) => void,
   *   getSurfaceStore?: () => MetabrowserSurfaceStore | null,
   * }} shell
   */
  function createViewMount(shell) {
    const getStore = () => resolveSurfaceStore(shell.getSurfaceStore);
    /**
     * @param {number} claim
     * @param {string} kind
     * @param {Record<string, unknown>} context
     */
    return async (claim, kind, context) => {
      const { sdk } = shell;
      const page = kind === "issue";
      const what = page ? "issue pages" : "the list of issues";
      const failed = page ? "the issue page" : what;
      let view = null;
      try {
        await sdk.ensureKindAssets(kind);
        view = sdk.getRegisteredView(kind, kind);
      } catch (error) {
        console.error(`metabrowser: ${what} could not load`, error);
        shell.showLoadFailure(claim, failed);
        return null;
      }
      if (!shell.isCurrent(claim)) {
        return null;
      }
      if (!view) {
        shell.renderHtml(`<div class="preview-empty">No plugin renders ${what} here.</div>`, claim);
        return null;
      }
      const spec = issueSurfaceSpec(kind, context);
      const host = document.createElement("div");
      host.className = page ? `content-body ${kind}-host` : `${kind}-host`;
      const store = getStore();
      const retained = shell.beginNavigation(claim);
      /** @type {SurfaceStage | null} */
      let surfaceStage = null;
      /** @type {(() => void) | null} */
      let cleanupStage = null;
      if (store && retained) {
        surfaceStage = store.stage({
          key: spec.key,
          tab: spec.tab,
          kind: spec.kind,
          claim,
          retainable: spec.retainable,
          preferDetached: spec.preferDetached,
        });
        surfaceStage.host.appendChild(host);
      } else {
        cleanupStage = retained ? shell.stageNode(host, claim) : null;
        if (!retained) {
          shell.renderNode(host, claim);
        }
      }
      let disposed = false;
      /** @type {PendingSurfaceRecord | null} */
      let pendingRecord = null;
      let rawPayloadBytes = 0;
      /** @param {number} bytes */
      function onRawPayloadBytes(bytes) {
        if (disposed || bytes === rawPayloadBytes) {
          return;
        }
        rawPayloadBytes = bytes;
        // A refresh can finish after commit, including while the page is suspended.
        const owner = surfaceStage?.committed ? surfaceStage.host : pendingRecord?.host;
        if (owner) {
          getStore()?.updateEntryMeta(owner, { rawPayloadBytes });
        }
      }
      let instance;
      try {
        instance =
          /** @type {{flush?: () => void, ready?: Promise<void>, activate?: () => void, cancelPending?: () => void, suspend?: () => void, resume?: (ctx?: Record<string, unknown>) => void, trim?: () => boolean, queryChanged?: () => boolean, dispose?: () => void}} */ (
            (await view.render(host, { kind, ...context, onRawPayloadBytes })) ?? {}
          );
      } catch (error) {
        if (surfaceStage) {
          store?.cancelStage(surfaceStage);
        }
        cleanupStage?.();
        shell.endNavigation(claim);
        if (shell.isCurrent(claim)) {
          shell.showLoadFailure(claim, failed);
        }
        console.error(`metabrowser: ${what} could not render`, error);
        return null;
      }
      /** @type {Record<string, unknown> | null} */
      let wrappedHandleRef = null;
      const stop =
        typeof instance.cancelPending === "function"
          ? () => {
              host.inert = true;
              instance.cancelPending?.();
            }
          : undefined;
      const dispose = () => {
        if (disposed) {
          return;
        }
        disposed = true;
        if (surfaceStage && !surfaceStage.committed && !surfaceStage.cancelled) {
          store?.cancelStage(surfaceStage);
        }
        if (pendingRecord && window.__metabrowserPendingSurface === pendingRecord) {
          window.__metabrowserPendingSurface = null;
        }
        cleanupStage?.();
        if (wrappedHandleRef) {
          hostSurfaceHooks.get(wrappedHandleRef)?.onDispose();
        }
        instance.dispose?.();
        shell.endNavigation(claim);
      };
      /** @type {SurfaceLifecycle} */
      const lifecycle = {
        suspend() {
          instance.suspend?.();
          if (wrappedHandleRef) {
            hostSurfaceHooks.get(wrappedHandleRef)?.onSuspend();
          }
        },
        resume(ctx) {
          instance.resume?.(ctx);
        },
        ...(typeof instance.trim === "function" ? { trim: () => instance.trim?.() === true } : {}),
        dispose,
      };
      if (!shell.isCurrent(claim)) {
        dispose();
        return null;
      }
      if (!surfaceStage && !retained) {
        // Non-retained direct loads already mounted `host` before `view.render` populated its
        // frame-0 eyebrow; sync pane shortcuts now so `U` works before `instance.ready` settles.
        shell.endNavigation(claim);
      }
      const ready = Promise.resolve(instance.ready).then(
        () => {
          if (disposed || !shell.isCurrent(claim)) {
            return;
          }
          const liveStore = getStore();
          const validator = surfaceValidatorSnapshot();
          const address = window.location?.pathname ?? "";
          const paneAttrs = { scrollAddress: address };
          if (liveStore && surfaceStage) {
            const preview =
              typeof document !== "undefined" && typeof document?.getElementById === "function"
                ? document.getElementById("preview-pane")
                : null;
            const prevAddress = preview?.dataset?.scrollAddress ?? "";
            window.MetabrowserSurfaceStore?.clearUnmanagedHosts?.(preview);
            const committed = liveStore.commit(surfaceStage, {
              rawPayloadBytes,
              validator,
              lifecycle,
              previewOwner: "issue",
              paneAttrs,
              retainable: spec.retainable,
              preferDetached: spec.preferDetached,
            });
            if (!committed) {
              dispose();
              return;
            }
            if (preview && typeof preview.scrollTop === "number" && prevAddress !== address) {
              preview.scrollTop = 0;
            }
            instance.activate?.();
            shell.endNavigation(claim);
            return;
          }
          if (retained) {
            shell.renderNode(host, claim);
            cleanupStage?.();
          }
          const parent = host.parentElement;
          const surfaceHost = parent?.classList?.contains("preview-surface-host") ? parent : null;
          if (surfaceHost) {
            if (
              window.__metabrowserPendingSurface &&
              window.__metabrowserPendingSurface.host !== surfaceHost
            ) {
              disposePendingSurface();
            }
            if (surfaceHost.dataset) {
              surfaceHost.dataset.surfaceState = "active";
              surfaceHost.dataset.surfaceKey = spec.key;
            }
            pendingRecord = {
              host: surfaceHost,
              get rawPayloadBytes() {
                return rawPayloadBytes;
              },
              key: spec.key,
              tab: spec.tab,
              kind: spec.kind,
              claim,
              retainable: spec.retainable,
              preferDetached: spec.preferDetached,
              validator,
              lifecycle,
              previewOwner: "issue",
              paneAttrs,
            };
            if (liveStore) {
              liveStore.adopt(pendingRecord);
            } else {
              window.__metabrowserPendingSurface = pendingRecord;
            }
          }
          instance.activate?.();
          shell.endNavigation(claim);
        },
        (error) => {
          dispose();
          if (shell.isCurrent(claim)) {
            shell.showLoadFailure(claim, failed);
          }
          console.error("metabrowser: issue readiness failed", error);
          throw error;
        },
      );
      const wrappedHandle = { ...instance, ready, cancelPending: stop, dispose };
      wrappedHandleRef = wrappedHandle;
      return wrappedHandle;
    };
  }

  /**
   * Wire the shell's issue page host from a narrow set of shell callbacks so `app.js`
   * pays zero eager startup bytes for issue-route plumbing.
   *
   * @param {{
   *   sdk: MetabrowserPublicSdk,
   *   isCurrent(claim: number): boolean,
   *   claim(): number,
   *   renderHtml(html: string, claim: number): unknown,
   *   renderNode(node: HTMLElement, claim: number): unknown,
   *   beginNavigation(claim: number): boolean,
   *   endNavigation(claim: number): void,
   *   stageNode(node: HTMLElement, claim: number): (() => void) | null,
   *   showLoadFailure(claim: number, what: string): void,
   *   onNavigate(mode: "push" | "replace", href: string): void,
   *   getSurfaceStore?: () => MetabrowserSurfaceStore | null,
   * }} shell
   */
  function createShellHost(shell) {
    const mountView = createViewMount(shell);
    return createIssuePageHost({
      claim: shell.claim,
      isCurrent: shell.isCurrent,
      mount: (claim, route, open) => mountView(claim, "issue", { number: route.number, open }),
      mountList: (claim) => mountView(claim, "issue-list", {}),
      pathname: () => window.location.pathname,
      pushHref: (href) => shell.onNavigate("push", href),
      replaceHref: (href) => shell.onNavigate("replace", href),
      getSurfaceStore: shell.getSurfaceStore,
    });
  }

  /**
   * Open an issue selected from Quick Search, revealing its row again if already shown.
   *
   * @param {number} number
   * @param {ReturnType<typeof createIssuePageHost>} host
   * @param {{ isStillCurrent: () => boolean, remember: () => void, revealAgain: () => void }} deps
   */
  async function openQuickSearch(number, host, deps) {
    if (!deps.isStillCurrent()) {
      return { status: "cancelled" };
    }
    deps.remember();
    const naming = () => parseIssue(window.location.pathname)?.number ?? null;
    const shown = naming() === number;
    const outcome = await host.open({ number });
    if (outcome.status === "opened" && shown && naming() === number) {
      deps.revealAgain();
    }
    return outcome.status === "opened"
      ? { ...outcome, focusTarget: document.getElementById("preview-pane") }
      : outcome;
  }

  /**
   * Show the issue detail page or issues list for *pathname* on *host*.
   *
   * @param {string} pathname
   * @param {ReturnType<typeof createIssuePageHost>} host
   */
  function applyRoute(pathname, host) {
    const issueRoute = parseIssue(pathname);
    if (issueRoute) {
      return host.show(issueRoute);
    }
    if (pathname === ISSUES_PATH) {
      return host.showList();
    }
    return { status: "cancelled" };
  }

  window.MetabrowserIssueRoute = Object.freeze({
    attachedHost: () => attached,
    onPageChange(listener) {
      pageListeners.add(listener);
      return () => pageListeners.delete(listener);
    },
    applyRoute,
    createIssuePageHost,
    createShellHost,
    createViewMount,
    issueHistoryAction,
    issueHref,
    issuesHref,
    openQuickSearch,
    parseIssue,
    parseIssues,
  });
})();
