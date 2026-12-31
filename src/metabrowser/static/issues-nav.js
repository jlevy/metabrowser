// The Issues tab's host: the shell owns the tab, and a plugin owns the view.
//
// Loaded only in the deferred `shell-tools` bundle when the server drew the Issues tab
// (a GitHub repository whose local cache has not recorded `has_issues_enabled === false`).
// Plain folders never fetch this file. If a cold fetch discovers `has_issues_enabled: false`,
// `onIssuesDisabled()` cleanly removes the tab via `removeNavPanel("issues")` with zero error
// flash and falls back to Files if Issues was active.
//
// Every decision lives in `createIssuesNav` without touching a DOM; tests/dom/issues-nav-session.js
// runs the same production functions browserlessly.

(() => {
  const PANEL_ID = "issues";
  const KIND = "issue-list";
  const KEY_SCOPE = "issue-rows";
  const PREFETCH_IDLE_TIMEOUT_MS = 2000;

  /**
   * What an address names in the Issues space: either `/issues[?state=...]` or `/issue/<n>`.
   *
   * @param {MetabrowserPublicIssueRouteRuntime} routes
   * @param {string} pathname
   * @param {string} search
   * @returns {Readonly<{page: number | null, filter: string | null}> | null}
   */
  function issueAddress(routes, pathname, search) {
    const list = routes.parseIssues(pathname, search);
    if (list !== null) {
      return Object.freeze({ page: null, filter: list.state });
    }
    const page = routes.parseIssue(pathname);
    return page === null ? null : Object.freeze({ page: page.number, filter: null });
  }

  /**
   * Which tab an address shows, given the tab currently showing; null to leave it.
   *
   * @param {MetabrowserPublicIssueRouteRuntime} routes
   * @param {string} pathname
   * @param {string} search
   * @param {string | null} active
   * @returns {string | null}
   */
  function tabForAddress(routes, pathname, search, active) {
    if (issueAddress(routes, pathname, search) !== null) {
      return active === PANEL_ID ? null : PANEL_ID;
    }
    return active === PANEL_ID && pathname.startsWith("/view/") ? "files" : null;
  }

  /**
   * Update only `state` in a list query string, preserving active `?q=`, facets, sort,
   * order, and `?density=` while dropping incompatible `substate` on state changes.
   *
   * @param {string} basePath
   * @param {string} search
   * @param {string} state
   */
  function listHrefWithState(basePath, search, state) {
    const prev = new URLSearchParams(search);
    const prevState = prev.get("state") || "open";
    const next = new URLSearchParams();
    if (state !== "open") {
      next.set("state", state);
    }
    for (const [key, value] of prev.entries()) {
      if (key === "state" || (key === "substate" && state !== prevState)) {
        continue;
      }
      next.append(key, value);
    }
    const qs = next.toString();
    return qs ? `${basePath}?${qs}` : basePath;
  }

  /**
   * @param {{
   *   routes: MetabrowserPublicIssueRouteRuntime,
   *   location(): {pathname: string, search: string},
   *   pushHref(href: string): void,
   *   syncListState?(state: string): boolean,
   *   activeTab(): string | null,
   *   registerPanel(panel: MetabrowserNavPanel): void,
   *   removePanel(panelId: string): void,
   *   activate(panelId: string): void,
   *   loadView(kind: string): Promise<MetabrowserPublicViewSpec | null | undefined>,
   *   container(): HTMLElement | null,
   *   toolbar?(): HTMLElement | null,
   *   metadata?(): HTMLElement | null,
   *   operationalStatus?(): HTMLElement | null,
   *   refreshParts?(): MetabrowserRefreshParts | null,
   *   scrollRoot(): HTMLElement | null,
   *   openIssue(route: {number: number, replace?: boolean}): Promise<unknown>,
   *   pageFor(number: number): unknown,
   *   schedulePrefetch(callback: () => void | Promise<unknown>): unknown,
   *   cancelPrefetch(handle: unknown): void,
   *   pauseForNavigation?(reason: string): number | undefined,
   *   resumeWhenIdle?(pauseGen?: number): void,
   *   prefetchList?(): void | Promise<unknown>,
   *   showFailure(container: HTMLElement): void,
   *   checkout?: boolean,
   *   onDisabled?: () => void,
   * }} deps
   */
  function createIssuesNav(deps) {
    const checkout = deps.checkout === true;
    /** @type {MetabrowserPublicIssuesPanelHandle | null} */
    let handle = null;
    /** @type {Promise<void> | null} */
    let mounting = null;
    let shown = false;
    let disposed = false;
    let disabled = false;
    /** @type {unknown} */
    let prefetch = null;
    let filter = "open";
    let preserveScroll = false;

    function address() {
      const { pathname, search } = deps.location();
      return issueAddress(deps.routes, pathname, search);
    }

    function cancelPrefetch() {
      if (prefetch !== null) {
        deps.cancelPrefetch(prefetch);
        prefetch = null;
      }
    }

    /** Called by the view when the server reports `has_issues_enabled === false`. */
    function handleIssuesDisabled() {
      if (disabled || disposed) {
        return;
      }
      disabled = true;
      dispose();
      deps.removePanel(PANEL_ID);
      deps.onDisabled?.();
    }

    function ensureMounted() {
      if (handle !== null || disposed || disabled) {
        return Promise.resolve();
      }
      mounting ??= (async () => {
        cancelPrefetch();
        const container = deps.container();
        if (container === null) {
          return;
        }
        try {
          deps.prefetchList?.();
          const view = await deps.loadView(KIND);
          if (!view) {
            throw new Error("no plugin renders the list of issues");
          }
          const here = address();
          if (here?.filter) {
            filter = here.filter;
          }
          const mounted = /** @type {MetabrowserPublicIssuesPanelHandle | null | undefined} */ (
            await view.render(container, {
              kind: KIND,
              issuesNav: Object.freeze({
                filter,
                current: here?.page ?? null,
                shown,
                checkout,
                toolbar: deps.toolbar?.() ?? null,
                metadata: deps.metadata?.() ?? null,
                operationalStatus: deps.operationalStatus?.() ?? null,
                refreshParts: deps.refreshParts?.() ?? null,
                scrollRoot: deps.scrollRoot(),
                open: (/** @type {{number: number, replace?: boolean}} */ route) => {
                  const pauseGen = deps.pauseForNavigation?.("nav:issues:open");
                  return Promise.resolve(deps.openIssue(route)).finally(() => {
                    deps.resumeWhenIdle?.(pauseGen);
                  });
                },
                pageFor: (/** @type {number} */ number) => deps.pageFor(number),
                onPageChange: (listener) => deps.routes.onPageChange(listener),
                filterChanged,
                onIssuesDisabled: handleIssuesDisabled,
              }),
            })
          );
          if (disposed || disabled) {
            mounted?.dispose();
            return;
          }
          handle = mounted ?? null;
          handle?.setShown(shown);
          const there = address();
          handle?.setCurrent(there?.page ?? null, { preserveScroll });
        } catch (error) {
          console.error("metabrowser issues tab: the list could not load", error);
          if (shown && !disposed && !disabled) {
            deps.showFailure(container);
          }
        }
      })().finally(() => {
        mounting = null;
      });
      return mounting;
    }

    /** @param {string} state */
    function filterChanged(state) {
      filter = state;
      const { pathname, search } = deps.location();
      if (deps.routes.parseIssues(pathname, search) !== null) {
        if (deps.syncListState?.(state) === true) {
          return;
        }
        deps.pushHref(listHrefWithState("/issues", search, state));
      }
    }

    function onShow() {
      if (disabled) {
        return;
      }
      shown = true;
      const pauseGen = deps.pauseForNavigation?.("nav:issues");
      if (handle === null) {
        void ensureMounted()
          .then(() => /** @type {any} */ (handle)?.whenReady?.())
          .finally(() => {
            deps.resumeWhenIdle?.(pauseGen);
          });
      } else {
        void Promise.resolve(handle.setShown(true)).finally(() => {
          deps.resumeWhenIdle?.(pauseGen);
        });
      }
    }

    function onHide() {
      shown = false;
      handle?.setShown(false);
    }

    function focusRow() {
      const container = deps.container();
      const row =
        container?.querySelector('.github-issues-row[tabindex="0"]') ??
        container?.querySelector(".github-issues-row");
      if (row instanceof HTMLElement) {
        row.focus();
        return true;
      }
      return false;
    }

    function currentFilter() {
      const live = /** @type {{currentFilter?: () => string} | null} */ (handle)?.currentFilter?.();
      return live === "open" || live === "closed" || live === "all" ? live : filter;
    }

    /** @param {{preserveScroll?: boolean, again?: boolean}} [options] */
    function routeChanged(options = {}) {
      if (disposed || disabled) {
        return;
      }
      const { pathname, search } = deps.location();
      preserveScroll = options.preserveScroll === true;
      const targetTab = tabForAddress(deps.routes, pathname, search, deps.activeTab());
      if (targetTab !== null) {
        deps.activate(targetTab);
      }
      const here = issueAddress(deps.routes, pathname, search);
      if (here !== null && here.filter !== null) {
        const changed = here.filter !== currentFilter();
        filter = here.filter;
        if (changed) {
          handle?.setFilter?.(filter);
        }
      }
      handle?.setCurrent(here?.page ?? null, {
        preserveScroll,
        again: options.again === true,
      });
    }

    /** @param {{scroll: "nearest" | "keep", again?: boolean}} how */
    function reveal(how) {
      routeChanged({ preserveScroll: how.scroll === "keep", again: how.again === true });
    }

    function home() {
      filter = "open";
      if (typeof handle?.home === "function") {
        handle.home();
      } else {
        handle?.setFilter?.("open");
      }
    }

    function start() {
      if (disposed || disabled) {
        return;
      }
      deps.registerPanel({
        id: PANEL_ID,
        label: "Issues",
        focusRow,
        onFirstShow: null,
        onShow,
        onHide,
        reveal,
        home,
      });
      const active = deps.activeTab();
      const { pathname, search } = deps.location();
      const here = issueAddress(deps.routes, pathname, search);
      if (active === PANEL_ID || here !== null) {
        shown = true;
        if (active !== PANEL_ID) {
          deps.activate(PANEL_ID);
        }
        void ensureMounted();
      } else {
        prefetch = deps.schedulePrefetch(() => {
          prefetch = null;
          if (!disposed && !disabled && handle === null) {
            return ensureMounted();
          }
        });
      }
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      cancelPrefetch();
      handle?.dispose();
      handle = null;
    }

    return Object.freeze({
      start,
      dispose,
      currentFilter,
      overviewHref: () => deps.routes.issuesHref(currentFilter()),
      routeChanged,
      onShow,
      onHide,
      focusRow,
      isDisabled: () => disabled,
      move: (/** @type {-1 | 1} */ delta) => handle?.move?.(delta) ?? false,
      edge: (/** @type {"first" | "last"} */ end) => handle?.edge?.(end) ?? false,
      activateRow: () => handle?.activateRow?.() ?? false,
      released: () => handle?.released?.(),
    });
  }

  /**
   * Register keyboard commands for focused Issues list rows (`issue-rows` scope).
   *
   * @param {ReturnType<typeof createIssuesNav>} nav
   * @param {MetabrowserPublicShortcutRegistry} shortcuts
   */
  function registerKeys(nav, shortcuts) {
    return [
      shortcuts.register({
        bindings: [{ key: "ArrowDown" }, { key: "j" }],
        copy: {
          action: "Next issue",
          description: "Move to the next issue row.",
          hint: "Next row",
        },
        group: "issues",
        handler: () => nav.move(1),
        id: "issues.next",
        order: 10,
        repeat: true,
        scope: KEY_SCOPE,
        surfaces: { help: "always" },
      }),
      shortcuts.register({
        bindings: [{ key: "ArrowUp" }, { key: "k" }],
        copy: {
          action: "Previous issue",
          description: "Move to the previous issue row.",
          hint: "Previous row",
        },
        group: "issues",
        handler: () => nav.move(-1),
        id: "issues.previous",
        order: 20,
        repeat: true,
        scope: KEY_SCOPE,
        surfaces: { help: "always" },
      }),
      shortcuts.register({
        bindings: [{ key: "Home" }],
        copy: {
          action: "First issue",
          description: "Jump to the first issue row.",
          hint: "First row",
        },
        group: "issues",
        handler: () => nav.edge("first"),
        id: "issues.first",
        order: 30,
        scope: KEY_SCOPE,
        surfaces: { help: "always" },
      }),
      shortcuts.register({
        bindings: [{ key: "End" }],
        copy: {
          action: "Last issue",
          description: "Jump to the last issue row.",
          hint: "Last row",
        },
        group: "issues",
        handler: () => nav.edge("last"),
        id: "issues.last",
        order: 40,
        scope: KEY_SCOPE,
        surfaces: { help: "always" },
      }),
      shortcuts.register({
        bindings: [{ key: "Enter" }],
        copy: {
          action: "Open issue",
          description: "Open the focused issue.",
          hint: "Open",
        },
        group: "issues",
        handler: () => nav.activateRow(),
        id: "issues.open",
        order: 50,
        scope: KEY_SCOPE,
        surfaces: { help: "always" },
      }),
    ];
  }

  /** @type {ReturnType<typeof createIssuesNav> | null} */
  let current = null;
  /** @type {AbortController | null} */
  let listening = null;
  const WALK_KEYS = new Set(["ArrowUp", "ArrowDown", "j", "k", "J", "K"]);
  /** @type {Array<() => void>} */
  let unregisterKeys = [];
  /** @type {(() => void) | null} */
  let deactivateScope = null;
  /** @type {string | null} */
  let activeScope = null;
  /** @type {MetabrowserPublicShortcutRegistry | null} */
  let boundShortcuts = null;
  /** @type {Promise<void> | null} */
  let initPromise = null;
  let disabled = false;

  /** @param {EventTarget | null} target */
  const scopeOf = (target) =>
    !(target instanceof Element)
      ? null
      : target.closest(".github-issues-row") !== null
        ? KEY_SCOPE
        : null;

  function leaveScope() {
    deactivateScope?.();
    deactivateScope = null;
    activeScope = null;
  }

  /** @param {MetabrowserPublicShortcutRegistry | null} shortcuts */
  function bindShortcuts(shortcuts) {
    for (const unregister of unregisterKeys) {
      unregister();
    }
    unregisterKeys = [];
    leaveScope();
    boundShortcuts = shortcuts;
    if (current !== null && shortcuts !== null) {
      unregisterKeys = registerKeys(current, shortcuts);
    }
  }

  async function init() {
    if (disabled || current !== null) {
      return;
    }
    if (initPromise !== null) {
      return initPromise;
    }
    const shell = window.MetabrowserShell;
    const assets = window.MetabrowserAssets;
    if (!shell || !assets) {
      return;
    }
    const run = (async () => {
      if (!window.MetabrowserIssueRoute) {
        await assets.ensureAsset("issue-route");
      }
      if (disabled || current !== null) {
        return;
      }
      const routes = window.MetabrowserIssueRoute;
      const sdk = window.metabrowser;
      if (!routes || !sdk) {
        return;
      }
      const warmup = /** @type {{
        registerWarmup?: (
          tier: "T1" | "T2" | "T3",
          id: string,
          fn: (ctx: {signal: AbortSignal, generation: number}) => void | Promise<unknown>,
          options?: {priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number},
        ) => () => void,
        pauseForNavigation?: (reason?: string) => number,
        resumeWhenIdle?: () => void,
        generation?: () => number,
      } | null | undefined} */ (/** @type {any} */ (sdk)?.warmup);
      /** @param {string} reason */
      const pauseWarmup = (reason) => warmup?.pauseForNavigation?.(reason);
      /** @param {number | undefined} [pauseGen] */
      const resumeWarmup = (pauseGen) => {
        if (
          typeof warmup?.resumeWhenIdle === "function" &&
          (pauseGen === undefined ||
            typeof warmup?.generation !== "function" ||
            warmup.generation() === pauseGen)
        ) {
          warmup.resumeWhenIdle();
        }
      };
      const nav = createIssuesNav({
        routes,
        checkout: sdk.sourceKind() === "filesystem" || Boolean(window.METABROWSER_SOURCE_CHECKOUT),
        location: () => window.location,
        syncListState: (state) =>
          routes.attachedHost()?.listPage?.()?.applyStateFromSidebar?.(state) === true,
        pushHref: (href) => {
          window.history.pushState(null, "", href);
          shell.rememberMainTabAddress();
        },
        activeTab: () =>
          document.querySelector(".nav-tab-bar .tab-btn.active")?.getAttribute("data-tab") ?? null,
        registerPanel: shell.registerNavPanel,
        removePanel: shell.removeNavPanel,
        activate: shell.activateNavPanel,
        loadView: async (kind) => {
          await sdk.ensureKindAssets(kind);
          return sdk.getRegisteredView(kind, kind);
        },
        container: () => document.getElementById("tab-issues"),
        toolbar: () => document.getElementById("nav-toolbar-issues"),
        metadata: () => document.getElementById("nav-metadata-issues"),
        operationalStatus: () => document.getElementById("nav-operational-status"),
        refreshParts: () => window.MetabrowserRefreshPlan?.plan() ?? null,
        scrollRoot: () => document.getElementById("tree-content"),
        openIssue: (route) =>
          shell.openIssue(route).catch((error) => {
            console.error("metabrowser issues tab: the issue could not open", error);
          }),
        pageFor: (number) => routes.attachedHost()?.pageFor(number) ?? null,
        pauseForNavigation: pauseWarmup,
        resumeWhenIdle: resumeWarmup,
        prefetchList: () => sdk.objects?.prefetchList?.(),
        schedulePrefetch: (callback) => {
          const run = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
            if (warmSignal?.aborted) {
              return;
            }
            await Promise.resolve(sdk.objects?.prefetchList?.()).catch(() => {});
            if (warmSignal?.aborted) {
              return;
            }
            await callback();
          };
          if (typeof warmup?.registerWarmup === "function") {
            return warmup.registerWarmup("T1", "nav:issues", ({ signal: s }) => run(s), {
              scope: "nav:issues",
              timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
            });
          }
          return sdk.whenIdle(() => void run(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
        },
        cancelPrefetch: (cancel) => /** @type {() => void} */ (cancel)(),
        showFailure(container) {
          const said = document.createElement("p");
          said.className = "github-pulls-empty";
          said.setAttribute("role", "alert");
          said.textContent = "Could not load the issues. Reload the page to try again.";
          container.replaceChildren(said);
        },
        onDisabled: () => {
          disabled = true;
          listening?.abort();
          listening = null;
          bindShortcuts(null);
          current = null;
        },
      });
      current = nav;
      bindShortcuts(shell.shortcuts());
      nav.start();
      if (disabled || current !== nav) {
        return;
      }
      const container = document.getElementById("tab-issues");
      listening = new AbortController();
      const { signal } = listening;
      const tabTrigger = document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]');
      /** @type {number | undefined} */
      let pointerPauseGen;
      tabTrigger?.addEventListener(
        "pointerdown",
        () => {
          pointerPauseGen = pauseWarmup("nav:issues");
          sdk.objects?.prefetchList?.();
        },
        { passive: true, signal },
      );
      const cancelPointerPause = () => {
        if (pointerPauseGen !== undefined) {
          resumeWarmup(pointerPauseGen);
          pointerPauseGen = undefined;
        }
      };
      tabTrigger?.addEventListener("pointercancel", cancelPointerPause, { passive: true, signal });
      tabTrigger?.addEventListener("pointerleave", cancelPointerPause, { passive: true, signal });
      container?.addEventListener(
        "focusin",
        (event) => {
          const scope = scopeOf(event.target);
          if (scope !== null && scope !== activeScope) {
            leaveScope();
            deactivateScope = boundShortcuts?.activateScope(scope) ?? null;
            activeScope = scope;
          }
        },
        { signal },
      );
      container?.addEventListener(
        "focusout",
        (event) => {
          if (scopeOf(/** @type {FocusEvent} */ (event).relatedTarget) !== activeScope) {
            leaveScope();
          }
        },
        { signal },
      );
      container?.addEventListener(
        "keyup",
        (event) => {
          if (WALK_KEYS.has(/** @type {KeyboardEvent} */ (event).key)) {
            nav.released();
          }
        },
        { signal },
      );
      window.addEventListener("popstate", () => nav.routeChanged(), { signal });
    })();
    initPromise = run;
    try {
      await run;
    } finally {
      if (initPromise === run) {
        initPromise = null;
      }
    }
  }

  function dispose() {
    disabled = false;
    listening?.abort();
    listening = null;
    bindShortcuts(null);
    current?.dispose();
    current = null;
    window.MetabrowserShell?.removeNavPanel(PANEL_ID);
  }

  window.MetabrowserIssuesNav = Object.freeze({
    bindShortcuts,
    createIssuesNav,
    currentFilter: () => current?.currentFilter() ?? "open",
    dispose,
    init,
    issueAddress,
    overviewHref: () => current?.overviewHref() ?? "/issues",
    registerKeys,
    routeChanged: (/** @type {{preserveScroll?: boolean}} */ options) =>
      current?.routeChanged(options),
    tabForAddress,
  });
})();
