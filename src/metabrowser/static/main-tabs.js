// Deferred shell controller for the Files, Pulls, and Commits tabs, and for going home
// from the folder's name above them, or by `0`.
(() => {
  // In tab order, each with its letter: F for Files, P for Pulls, H for commit History.
  // The letters name what each tab holds and mean the same wherever they are pressed
  // (docs/design-system.md, "Keyboard Shortcuts").
  const MAIN_TABS = [
    { id: "files", label: "Files", key: "f" },
    { id: "pulls", label: "Pulls", key: "p" },
    { id: "issues", label: "Issues", key: "i" },
    { id: "git", label: "Commits", key: "h" },
  ];

  /** @param {string} pathname */
  function isIssueAddress(pathname) {
    if (pathname === "/issues") {
      return true;
    }
    const routes = window.MetabrowserIssueRoute;
    if (routes) {
      return routes.parseIssue(pathname) !== null;
    }
    return /^\/issue\/[1-9][0-9]{0,9}\/?$/.test(pathname);
  }

  // The bare letter alone, as every shortcut is: Shift changes nothing.
  /** @param {string} key @returns {Parameters<Window["MetabrowserKeyboardShortcuts"]["describeBindings"]>[0]} */
  function tabBindings(key) {
    return [{ key }];
  }

  // How the reader reached what the address names (docs/design-system.md, "Navigation
  // Reveals the Item"): an open in the page (Quick Search, a link, a key, the address
  // bar's crumbs), the page loading at an address, Back or Forward, a row of the
  // navigation itself, a tab's button or letter returning to the tab's destination, or a
  // step within the item shown, such as a fragment.
  /** @type {readonly MetabrowserRevealRoute[]} */
  const REVEAL_ROUTES = Object.freeze(["open", "address", "history", "nav", "tab", "step"]);

  /**
   * The main tab that holds what an address names: Files for a file or folder, Commits
   * for a commit or the neutral Commits entry, Pulls for a pull request or the list; null
   * for an address no tab holds.
   *
   * @param {{pathname: string, search: string, hash: string}} address
   * @param {{routes: Window["MetabrowserNavigationRoute"], isPullAddress: (pathname: string) => boolean, gitLanding: boolean}} how
   * @returns {string | null}
   */
  function tabAtAddress(address, how) {
    if (how.gitLanding) {
      return "git";
    }
    const { pathname, search, hash } = address;
    if (how.routes.parse(pathname, search, hash)) {
      return "files";
    }
    if (how.routes.parseCommit(pathname)) {
      return "git";
    }
    if (isIssueAddress(pathname)) {
      return "issues";
    }
    return how.isPullAddress(pathname) ? "pulls" : null;
  }

  /**
   * The one rule for showing what an address names in the navigation pane: its tab comes
   * to the front, and its panel opens the folders or stack that hold it, selects it, and
   * scrolls it into view. Two routes differ. A tab's button or letter returns to the
   * tab's destination with the panel as the reader left it, so its scroll is kept. A step
   * within the item shown reveals nothing. No route moves focus: the panel selects, and
   * focus stays where the reader is reading.
   *
   * @param {string | null} tab The tab that holds the item, `tabAtAddress`.
   * @param {MetabrowserRevealRoute} route
   * @param {string} active The tab in front.
   * @returns {Readonly<{tab: string | null, switches: boolean, reveal: boolean, scroll: "nearest" | "keep"}>}
   */
  function revealPlan(tab, route, active) {
    if (!REVEAL_ROUTES.includes(route)) {
      throw new TypeError(`unknown reveal route: ${route}`);
    }
    if (tab === null) {
      return Object.freeze({ tab: null, switches: false, reveal: false, scroll: "keep" });
    }
    const keeps = route === "tab" || route === "step";
    return Object.freeze({
      tab,
      switches: tab !== active,
      reveal: route !== "step",
      scroll: keeps ? "keep" : "nearest",
    });
  }

  /**
   * The route of a Files landing the navigation controller applies, from its source and
   * the landing a tab switch or a history step began, if one did. An open in the page is
   * the reader's own, whatever landing came before it.
   *
   * @param {"startup" | "user" | "popstate"} source
   * @param {MetabrowserRevealRoute | null} pending
   * @returns {MetabrowserRevealRoute}
   */
  function landingRouteFor(source, pending) {
    if (source === "user") {
      return "open";
    }
    return pending ?? (source === "startup" ? "address" : "history");
  }

  /** @param {MetabrowserMainTabsDeps} deps */
  function create(deps) {
    const navBar = document.querySelector(".nav-tab-bar");
    /** @type {MetabrowserNavPanel[]} */
    let navPanels = [
      // Files is the server-rendered panel, so its focus hook is the shell's tree.
      {
        id: "files",
        label: "Files",
        focusRow: () => deps.focusFilesRow(),
        onFirstShow: null,
        onShow: () => deps.filesShown(),
        onHide: () => deps.filesHidden(),
        reveal: (how) => deps.revealFile(how),
        home: () => deps.resetFiles(),
      },
    ];
    /** @type {Set<string>} */
    const navPanelsShown = new Set(["files"]);
    /** The panel in front, and where each panel was scrolled to: they share one scroller. */
    let activeNavPanelId =
      navBar?.querySelector(".tab-btn.active")?.getAttribute("data-tab") ?? "files";
    /** @type {Map<string, number>} */
    const navPanelScroll = new Map();
    /** @type {Map<string, {href: string, state: unknown}>} */
    const mainTabDestinations = new Map();
    // The route of a Files landing a tab switch or a history step began: the navigation
    // controller applies it a task later, and reads it then (`landingRouteFor`).
    /** @type {MetabrowserRevealRoute | null} */
    let filesLandingRoute = null;
    let gitDiscoveryFinished = false;

    /** @param {string} panelId */
    function tabButton(panelId) {
      return /** @type {HTMLElement | null} */ (
        navBar?.querySelector(`.tab-btn[data-tab="${panelId}"]`) ?? null
      );
    }

    /** The registry the letters are bound to, and each present tab button's target in it.
     * None between a real `pagehide`, which disposes the registry, and the `pageshow`
     * that builds the next one, so a panel registered then gets its tab and no target.
     * @type {ReturnType<Window["MetabrowserKeyboardShortcuts"]["create"]> | null} */
    let boundShortcuts = null;
    /** @type {Map<string, ReturnType<ReturnType<Window["MetabrowserKeyboardShortcuts"]["create"]>["attachTarget"]>>} */
    const tabTargets = new Map();

    /**
     * Make a tab button its letter's target, which gives it the letter's
     * `aria-keyshortcuts` and, while Shift is held, its badge. A tab that is absent has
     * no target, so its letter stays reserved and does nothing.
     *
     * @param {string} panelId
     */
    function attachTabTarget(panelId) {
      const button = tabButton(panelId);
      if (!boundShortcuts || !button || !MAIN_TABS.some(({ id }) => id === panelId)) {
        return;
      }
      const attached = tabTargets.get(panelId);
      if (attached) {
        attached.retarget(button);
      } else {
        tabTargets.set(panelId, boundShortcuts.attachTarget(`main-tabs.${panelId}`, button));
      }
    }

    /**
     * Bind the letters to `shortcuts`, or to none: the shell passes `null` as it disposes
     * the registry, so nothing attaches to a disposed one.
     *
     * @param {ReturnType<Window["MetabrowserKeyboardShortcuts"]["create"]> | null} shortcuts
     */
    function bindShortcuts(shortcuts) {
      // A rebuilt registry starts with no targets; the old handles belonged to the one
      // a real pagehide disposed.
      boundShortcuts = shortcuts;
      tabTargets.clear();
      if (!shortcuts) {
        return;
      }
      for (const [index, { id, label, key }] of MAIN_TABS.entries()) {
        const action = `Open ${label}`;
        const bindings = tabBindings(key);
        shortcuts.register({
          id: `main-tabs.${id}`,
          group: "main-tabs",
          scope: "global",
          order: index + 1,
          bindings,
          copy: { action, description: `Switch to the ${label} tab when available.`, hint: label },
          surfaces: { help: "always", reveal: "always" },
          targeted: true,
          handler() {
            // The tab's own path, then its panel's row, so `F` then `↓` walks the tree;
            // the tab button keeps focus while the panel has no rows yet. A letter for
            // the tab already shown only moves focus.
            openMainTab(id);
            const panel = navPanels.find((candidate) => candidate.id === id);
            if (!panel?.focusRow?.()) {
              tabButton(id)?.focus();
            }
            return true;
          },
        });
        attachTabTarget(id);
      }
    }

    // Commits, asked for before Git discovery registered it: the server draws the tab at
    // first paint, about 50 to 100 ms before discovery, and a click or its shortcut there
    // did nothing. It opens on registration, unless discovery removes it.
    let gitOpenPending = false;

    /** @param {MetabrowserNavPanel} panel */
    function registerNavPanel(panel) {
      if (navPanels.some((existing) => existing.id === panel.id)) {
        return;
      }
      navPanels.push(panel);
      ensureNavPanelElements(panel);
      if (panel.id === "git" && gitOpenPending) {
        gitOpenPending = false;
        // After the panel's own registration has finished wiring it.
        void Promise.resolve().then(() => openMainTab("git"));
      }
    }

    // Create the button and container for a panel that was not in the
    // server-rendered markup, then make the button its letter's target. Idempotent, so
    // a re-registration after a root change does not duplicate the tab. Both elements
    // exist before the registry is reached, so the tab works whether or not one is bound.
    /** @param {MetabrowserNavPanel} panel */
    function ensureNavPanelElements(panel) {
      const content = document.getElementById("tree-content");
      if (!navBar || !content) {
        return;
      }
      const created = !tabButton(panel.id);
      if (created) {
        const btn = document.createElement("button");
        btn.className = "tab-btn";
        btn.type = "button";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", "false");
        btn.dataset.tab = panel.id;
        btn.textContent = panel.label;
        // In MAIN_TABS order, before the first later tab already drawn: the server shell
        // draws Pulls at first paint, and Commits arrives after it, once Git discovery
        // finishes.
        const at = MAIN_TABS.findIndex(({ id }) => id === panel.id);
        const later = at < 0 ? [] : MAIN_TABS.slice(at + 1);
        navBar.insertBefore(btn, later.map(({ id }) => tabButton(id)).find(Boolean) ?? null);
      }
      // A panel the server did not draw gets its toolbar and metadata band too, matching
      // server-rendered tabs (such as Commits registered dynamically on a checkout subdir).
      let toolbar = document.querySelector(`[data-nav-toolbar="${panel.id}"]`);
      if (!toolbar) {
        const createdToolbar = document.createElement("div");
        createdToolbar.className = "nav-toolbar";
        createdToolbar.id = `nav-toolbar-${panel.id}`;
        createdToolbar.dataset.navToolbar = panel.id;
        createdToolbar.hidden = true;
        content.before(createdToolbar);
        toolbar = createdToolbar;
      }
      if (
        !document.getElementById(`nav-metadata-${panel.id}`) &&
        typeof toolbar.after === "function"
      ) {
        const metadataBand = document.createElement("div");
        metadataBand.className = "nav-metadata-band";
        metadataBand.id = `nav-metadata-${panel.id}`;
        toolbar.after(metadataBand);
      }
      if (!content.querySelector(`[data-tab-content="${panel.id}"]`)) {
        const container = document.createElement("div");
        container.id = `tab-${panel.id}`;
        container.dataset.tabContent = panel.id;
        container.style.display = "none";
        content.appendChild(container);
      }
      if (created) {
        attachTabTarget(panel.id);
      }
    }

    /** @param {string} panelId */
    function removeNavPanel(panelId) {
      navPanels = navPanels.filter((panel) => panel.id !== panelId);
      navPanelsShown.delete(panelId);
      if (panelId === "git") {
        gitOpenPending = false;
      }
      const button = tabButton(panelId);
      const container = document
        .getElementById("tree-content")
        ?.querySelector(`[data-tab-content="${panelId}"]`);
      const wasActive = button?.classList.contains("active");
      tabTargets.get(panelId)?.detach();
      tabTargets.delete(panelId);
      button?.remove();
      container?.remove();
      // Its toolbar and metadata band go with it, or the orphaned band loses its hidden
      // toolbar sibling and becomes permanently visible under every remaining tab.
      document.getElementById(`nav-toolbar-${panelId}`)?.remove();
      document.getElementById(`nav-metadata-${panelId}`)?.remove();
      // Never leave the nav with no active tab: if the panel being removed
      // was the visible one, fall back to Files.
      if (wasActive) {
        activateNavPanel("files");
        if (panelId === "git" && deps.isGitHistoryLanding()) {
          void restoreNeutralGitPanel().catch((error) => {
            console.error("Could not restore Files after Git discovery failed", error);
          });
        }
      }
    }

    function hasGitPanel() {
      return navPanels.some((panel) => panel.id === "git");
    }

    async function restoreNeutralGitPanel() {
      if (!deps.isGitHistoryLanding()) {
        return;
      }
      if (hasGitPanel()) {
        activateNavPanel("git");
        return;
      }
      // Git discovery can fail between saving a history entry and reloading it.
      const state = { ...window.history.state };
      delete state.gitLanding;
      window.history.replaceState(state, "", window.MetabrowserNavigationRoute.href({ path: "" }));
      await deps.restore();
    }

    function mainTabAtAddress() {
      return tabAtAddress(window.location, {
        routes: window.MetabrowserNavigationRoute,
        isPullAddress: deps.isPullAddress,
        gitLanding: deps.isGitHistoryLanding(),
      });
    }

    /** @param {string} panelId */
    function overviewHrefFor(panelId) {
      if (panelId === "pulls") {
        return window.MetabrowserPullsNav?.overviewHref?.() ?? "/pulls";
      }
      if (panelId === "issues") {
        return window.MetabrowserIssuesNav?.overviewHref?.() ?? "/issues";
      }
      return null;
    }

    function syncActiveTabTips() {
      const { pathname } = window.location;
      const pullsBtn = tabButton("pulls");
      if (pullsBtn) {
        if (activeNavPanelId === "pulls" && pathname !== "/pulls" && deps.isPullAddress(pathname)) {
          pullsBtn.setAttribute?.("data-tip-text", "Show all pull requests");
        } else {
          pullsBtn.removeAttribute?.("data-tip-text");
        }
      }
      const issuesBtn = tabButton("issues");
      if (issuesBtn) {
        if (activeNavPanelId === "issues" && pathname !== "/issues" && isIssueAddress(pathname)) {
          issuesBtn.setAttribute?.("data-tip-text", "Show all issues");
        } else {
          issuesBtn.removeAttribute?.("data-tip-text");
        }
      }
    }

    // Files, Pulls, and Issues return to what they last showed. Commits keeps no destination:
    // a switch to it always lands on the newest commit (openMainTab).
    function rememberMainTabAddress() {
      window.MetabrowserPageLabels?.addressChanged();
      const panel = mainTabAtAddress();
      if (panel && panel !== "git") {
        const { pathname, search, hash } = window.location;
        mainTabDestinations.set(panel, {
          href: `${pathname}${search}${hash}`,
          state: window.history.state,
        });
      }
      syncActiveTabTips();
    }

    /**
     * A tab switch or a history step lands on *panelId*. A tab's own landing keeps the
     * panel's saved scroll; Back and Forward reveal the item the address names, as any
     * other route does (`revealPlan`).
     *
     * @param {string} panelId The panel whose route is landing.
     * @param {"tab" | "history"} route
     */
    function markMainTabLanding(panelId, route) {
      const scroll = navPanelScroll.get(panelId);
      const keep = revealPlan(panelId, route, activeNavPanelId).scroll === "keep";
      const keepSaved = keep && scroll !== undefined;
      // A first visit has no scroll to keep: it opens the tab's default destination.
      filesLandingRoute =
        panelId === "files" ? (keepSaved ? "tab" : route === "tab" ? "open" : route) : null;
      activateNavPanel(panelId);
      if (panelId === "pulls" || panelId === "issues") {
        const scroller = document.getElementById("tree-content");
        const shown = scroller?.scrollTop;
        if (panelId === "pulls") {
          window.MetabrowserPullsNav?.routeChanged({ preserveScroll: keepSaved });
        } else {
          window.MetabrowserIssuesNav?.routeChanged({ preserveScroll: keepSaved });
        }
        if (scroller && keepSaved && scroller.scrollTop !== shown) {
          scroller.scrollTop = /** @type {number} */ (scroll);
        }
      }
    }

    function scrollPreviewTop() {
      const preview = document.getElementById("preview-pane");
      if (preview) {
        preview.scrollTop = 0;
      }
    }

    /**
     * A click or shortcut on one of the main navigation tabs.
     *
     * @param {string} panelId
     * @param {{fromClick?: boolean}} [options]
     */
    function openMainTab(panelId, options = {}) {
      /** @type {any} */ (window.metabrowser)?.warmup?.pauseForNavigation?.(`tab:${panelId}`);
      // A press on another tab replaces a pending Commits press.
      if (panelId !== "git") {
        gitOpenPending = false;
      }
      if (panelId === activeNavPanelId) {
        if (options.fromClick !== true || (panelId !== "pulls" && panelId !== "issues")) {
          return;
        }
        const base = panelId === "pulls" ? "/pulls" : "/issues";
        const { pathname, search, hash } = window.location;
        const notifyOverview = () => {
          if (panelId === "pulls") {
            window.MetabrowserPullsNav?.routeChanged({ preserveScroll: true });
          } else {
            window.MetabrowserIssuesNav?.routeChanged({ preserveScroll: true });
          }
        };
        if (pathname !== base) {
          deps.flushPage();
          const href = overviewHrefFor(panelId) ?? base;
          land(panelId, href, null, () => {
            notifyOverview();
            scrollPreviewTop();
          });
          return;
        }
        const compact = new URLSearchParams(search).get("density") === "compact";
        const cleanHref = compact ? `${base}?density=compact` : base;
        if (`${pathname}${search}${hash}` === cleanHref) {
          scrollPreviewTop();
          return;
        }
        land(panelId, cleanHref, null, () => {
          notifyOverview();
          scrollPreviewTop();
        });
        return;
      }
      // The server draws Commits for a repository before Git discovery registers it.
      if (panelId === "git" && !hasGitPanel()) {
        gitOpenPending = true;
        return;
      }
      deps.flushPage();
      rememberMainTabAddress();
      const saved = mainTabDestinations.get(panelId);
      if (panelId === mainTabAtAddress()) {
        activateNavPanel(panelId);
        return;
      }
      // First visit (or first visit after Home) opens each tab's overview page (`/pulls`,
      // `/issues`, or `/view/`). Returning from another tab restores the saved destination
      // verbatim, including query parameters and detail pages.
      const href =
        saved?.href ??
        overviewHrefFor(panelId) ??
        window.MetabrowserNavigationRoute.href({ path: "" });
      // A switch to Commits names no commit, so it pushes the neutral history entry, which
      // has no route of its own, and the Git panel selects the newest commit there,
      // replacing the entry with that commit's address (git-panel.js, landOnNewestCommit).
      // The newest commit is the top row, so the panel starts from its top.
      const state = panelId === "git" ? { gitLanding: true } : (saved?.state ?? null);
      if (panelId === "git") {
        navPanelScroll.delete("git");
      }
      land(panelId, href, state, () => markMainTabLanding(panelId, "tab"));
    }

    /**
     * Open an address that Pulls or Commits holds, in place, as a link in a text names it
     * (the SDK's `navigation.openRoute`): a pull request's page, one of its tabs or changed
     * files, a stack's page, the list, or a commit. It is the reader's open of that address,
     * so it pushes an entry, its tab comes to the front and its panel reveals the item, as
     * any open does (`revealPlan`), and the pane shows it as it shows a tab's destination
     * (`openMainTab`). A pull request's page that holds the pane writes its place into its
     * own entry first.
     *
     * The address shown is opened again where it is, as `navigation.open` and a pull
     * request's page open theirs: it pushes no entry and lands nothing, so the page keeps
     * its place, and its panel reveals the item again, as Quick Search for the item shown
     * does (`revealAtAddress`'s *again*).
     *
     * It answers whether it opened the address, and opens nothing for an address it cannot
     * show in place: a file's, which `navigation.open` opens; one on another origin, or no
     * tab's; a pull request's that the routes do not read, or before they have loaded; a
     * commit before the Commits tab is here; and any before the tab that holds it has its
     * button. The browser then follows the link.
     *
     * @param {string} href
     * @returns {boolean}
     */
    function openRoute(href) {
      const routes = window.MetabrowserNavigationRoute;
      const pulls = window.MetabrowserPullRoute;
      let here;
      let address;
      try {
        here = new URL(window.location.href);
        address = new URL(href, here);
        if (address.origin !== here.origin) {
          return false;
        }
      } catch {
        return false;
      }
      const { pathname, search, hash } = address;
      const panelId = tabAtAddress(address, {
        routes,
        isPullAddress: deps.isPullAddress,
        gitLanding: false,
      });
      // An address in the pull requests' space that names a page or the list, as the pane
      // shows them (app.js, applyNavigationTarget); a stack's page is in that space too.
      const pullPage =
        pulls !== undefined &&
        (pulls.parsePull(pathname) ?? pulls.parseStack(pathname) ?? pulls.parsePulls(pathname)) !==
          null;
      const issuePage = isIssueAddress(pathname);
      const opens =
        panelId === "git"
          ? hasGitPanel()
          : panelId === "pulls"
            ? pullPage
            : panelId === "issues" && issuePage;
      if (panelId === null || !opens || !tabButton(panelId)) {
        return false;
      }
      gitOpenPending = false;
      if (`${pathname}${search}${hash}` === `${here.pathname}${here.search}${here.hash}`) {
        void revealAtAddress("open", { again: true }).catch((error) => {
          console.error("Could not reveal the opened address", error);
        });
        if (hash) {
          window.dispatchEvent(new Event("hashchange"));
        }
        return true;
      }
      deps.flushPage();
      rememberMainTabAddress();
      land(panelId, `${pathname}${search}${hash}`, null, () => {
        void revealAtAddress("open").catch((error) => {
          console.error("Could not reveal the opened address", error);
        });
      });
      return true;
    }

    function leavePreview() {
      if (typeof deps.suspendPreview === "function") {
        deps.suspendPreview();
      } else {
        deps.cancelPreview();
      }
    }

    /**
     * Push *href*, an address *panelId* holds, and apply it: *show* brings the panel to the
     * front, the shell shows what the address names in the pane, and the Commits panel
     * selects the commit it names. A switch of tab takes the pane from what the tab it
     * leaves showed, as Back's does (`onHistory`); within one tab, what the address names
     * claims the pane as it shows, so a pull request's page shown lands on another of its
     * tabs in place.
     *
     * @param {string} panelId
     * @param {string} href
     * @param {unknown} state
     * @param {() => void} show
     */
    function land(panelId, href, state, show) {
      if (
        (panelId === "pulls" || panelId === "issues") &&
        window.METABROWSER_TREE_SOURCE !== undefined
      ) {
        window.location.assign(href);
        return;
      }
      if (panelId !== activeNavPanelId) {
        leavePreview();
      }
      window.history.pushState(state, "", href);
      rememberMainTabAddress();
      show();
      if (panelId !== "pulls") {
        window.MetabrowserPullsNav?.routeChanged();
      }
      if (panelId !== "issues") {
        window.MetabrowserIssuesNav?.routeChanged();
      }
      void deps.restore().catch((error) => {
        console.error("Could not restore main navigation tab", error);
      });
      if (panelId === "git") {
        void window.MetabrowserGitPanel?.restoreCommitLanding();
      }
    }

    /** @param {string} panelId */
    function activateNavPanel(panelId) {
      if (
        !navBar ||
        !tabButton(panelId) ||
        (panelId === activeNavPanelId && navPanelsShown.has(panelId))
      ) {
        return;
      }
      // Mark the panel and restore its scroll. The route's producer owns the preview.
      var leaving = activeNavPanelId;
      var scroller = document.getElementById("tree-content");
      if (leaving !== panelId && scroller) {
        navPanelScroll.set(leaving, scroller.scrollTop);
      }
      activeNavPanelId = panelId;
      navBar.querySelectorAll(".tab-btn").forEach((element) => {
        const btn = /** @type {HTMLElement} */ (element);
        const selected = btn.dataset.tab === panelId;
        btn.classList.toggle("active", selected);
        btn.setAttribute("aria-selected", selected ? "true" : "false");
      });
      scroller?.querySelectorAll("[data-tab-content]").forEach((element) => {
        const panel = /** @type {HTMLElement} */ (element);
        panel.style.display = panel.dataset.tabContent === panelId ? "" : "none";
      });
      // The filter bar is chrome for the file tree, and it sits outside the
      // tab containers on purpose — a tree reload replaces #tab-files
      // wholesale, and the bar has to survive that and stay put while the
      // tree scrolls. Being outside means the loop above does not reach it,
      // so a panel that is not Files would otherwise keep a bar of file
      // filters on screen above content they cannot filter. The bar is the
      // Files tab's toolbar in one slot every tab fills with its own, at one
      // height while each is one line, so the panel below starts at one y on
      // every tab. A toolbar its pane is too narrow for wraps instead of
      // scrolling (docs/design-system.md, "Navigation Toolbars Wrap").
      for (const toolbar of document.querySelectorAll("[data-nav-toolbar]")) {
        const slot = /** @type {HTMLElement} */ (toolbar);
        slot.hidden = slot.dataset.navToolbar !== panelId;
      }
      // The served revision's row heads the two tabs that show it, Files and Commits, and
      // hides under Pulls, which has its own scope. It is one row with one chooser, so a
      // choice made under either tab is what both show (docs/design-system.md, "The Ref
      // Selector"). Its list closes on a switch, as each tab's own menus do.
      const sourceRow = document.getElementById("nav-source-ref");
      if (sourceRow) {
        sourceRow.hidden = panelId !== "files" && panelId !== "git";
      }
      if (leaving !== panelId) {
        window.MetabrowserSourceRefSelector?.mounted()?.close();
      }
      if (leaving !== panelId && scroller) {
        scroller.scrollTop = navPanelScroll.get(panelId) ?? 0;
        navPanels.find((candidate) => candidate.id === leaving)?.onHide?.();
      }
      // Hiding or restoring the bar changes which chrome the scroll shadow
      // belongs to, and no scroll event fires on a tab switch.
      deps.scrollShadow();

      const panel = navPanels.find((candidate) => candidate.id === panelId);
      if (panel && !navPanelsShown.has(panelId)) {
        navPanelsShown.add(panelId);
        panel?.onFirstShow?.();
      }
      panel?.onShow?.();
      syncActiveTabTips();
    }

    /**
     * Home: the served folder's home view, as a fresh load of `/view/` shows it
     * (docs/design-system.md, "Home"). The folder's name at the top of the nav and `0` come
     * here, from whichever tab is in front. Every tab forgets where it was, as a page that
     * has just loaded knows nowhere: Files and Pulls their destinations, and every panel
     * its scroll, so Files shows the top of its panel, Pulls next opens its list, a pull
     * request opened from it opens on Conversation, and Commits lands on its newest commit
     * as it always does. Every panel then puts back what a fresh load draws in it, by its
     * own `home`: Files its filters and tree, and Pulls its stacks, its rows' changed
     * files, and its Tab stop. The shell then opens the root at its default view.
     *
     * It is the reader's own open of `/view/`, so it pushes one history entry, none when
     * Files already shows the root at `/view/`, and Back returns to where the reader was:
     * a pull request's page writes its place into its entry first.
     *
     * @returns {Promise<unknown>}
     */
    function goHome() {
      /** @type {any} */ (window.metabrowser)?.warmup?.pauseForNavigation?.("nav.home");
      deps.flushPage();
      const homeDeps = /** @type {any} */ (deps);
      const preserveCleanRoot = homeDeps.isCleanHome?.() === true;
      homeDeps.clearSurfacePins?.({ preserveCleanRoot });
      gitOpenPending = false;
      mainTabDestinations.clear();
      navPanelScroll.clear();
      for (const panel of navPanels) {
        panel.home?.();
      }
      // The panels share one scroller, and the switch to Files keeps the offset of the
      // panel it leaves: at its top, that panel keeps none of the reader's either.
      const scroller = document.getElementById("tree-content");
      if (scroller) {
        scroller.scrollTop = 0;
      }
      return homeDeps.openHome({ preserveCleanRoot });
    }

    /**
     * Show what the address names in the navigation pane, by the one rule (`revealPlan`):
     * bring its tab to the front and have that tab's panel reveal it. Every route to an
     * item comes here: a file's landing (app.js, applyNavigationTarget), a pull request's
     * open and its rows' skim (app.js, revealPullAddress), and Quick Search. A commit's
     * address is the Git panel's own landing (git-panel.js, restoreCommitLanding), which
     * pages its history before it can reveal the row.
     *
     * *again* says the reader opened the item already shown again, as Quick Search for the
     * file or pull request shown does. It belongs to this call, and nothing keeps it: the
     * panel reveals the item although the address names what it already shows, where a
     * step within that item reveals nothing.
     *
     * @param {MetabrowserRevealRoute} route
     * @param {{isCurrent?: () => boolean, again?: boolean}} [how]
     * @returns {Promise<void>}
     */
    async function revealAtAddress(route, how = {}) {
      const plan = revealPlan(mainTabAtAddress(), route, activeNavPanelId);
      if (plan.tab === null) {
        return;
      }
      if (plan.switches) {
        // A file claims the pane itself; what another tab showed there goes now, as a
        // tab click's does. A pull request's page claims it as it opens.
        if (plan.tab === "files") {
          leavePreview();
        }
        activateNavPanel(plan.tab);
      }
      const panel = navPanels.find((candidate) => candidate.id === plan.tab);
      if (!plan.reveal || !panel?.reveal) {
        return;
      }
      await panel.reveal({
        scroll: plan.scroll,
        isCurrent: how.isCurrent ?? (() => true),
        again: how.again === true,
      });
    }

    function onHistory() {
      if (gitDiscoveryFinished && deps.isGitHistoryLanding() && !hasGitPanel()) {
        void restoreNeutralGitPanel().catch(console.error);
        return;
      }
      const panel = mainTabAtAddress();
      const switched = panel !== null && panel !== activeNavPanelId;
      if (switched) {
        leavePreview();
        markMainTabLanding(panel, "history");
      }
      rememberMainTabAddress();
      // The Files root and neutral Git history share a path.
      if (deps.isGitHistoryLanding() || (switched && panel === "files")) {
        void deps.restore().catch(console.error);
      }
    }

    rememberMainTabAddress();
    const initial = mainTabAtAddress();
    if (initial !== null && !deps.isGitHistoryLanding()) {
      activateNavPanel(initial);
    }
    const controller = Object.freeze({
      active: () => activeNavPanelId,
      activate: activateNavPanel,
      bindShortcuts,
      finishGitDiscovery() {
        gitDiscoveryFinished = true;
        // A Commits tab the server drew that discovery did not confirm goes.
        if (!hasGitPanel() && tabButton("git")) {
          removeNavPanel("git");
        }
        return restoreNeutralGitPanel();
      },
      home: goHome,
      /**
       * The route of the Files landing being applied (`landingRouteFor`). Read once: a
       * landing a tab switch or a history step began is taken by its own application.
       *
       * @param {"startup" | "user" | "popstate"} source
       */
      landingRoute(source) {
        const pending = filesLandingRoute;
        filesLandingRoute = null;
        return landingRouteFor(source, pending);
      },
      onHistory,
      open: openMainTab,
      openRoute,
      register: registerNavPanel,
      remember: rememberMainTabAddress,
      remove: removeNavPanel,
      reveal: revealAtAddress,
    });
    shellController = controller;
    return controller;
  }

  /**
   * The controller the shell made, which it makes once, for the SDK's
   * `navigation.openRoute`, which a startup script defines and which cannot reach the
   * shell's own copy. Null until the shell tools have loaded.
   *
   * @type {MetabrowserMainTabsController | null}
   */
  let shellController = null;

  /**
   * The shell's controller's `openRoute`, or false before the shell has made one, so the
   * browser follows the link.
   *
   * @param {string} href
   * @returns {boolean}
   */
  function openShellRoute(href) {
    return shellController?.openRoute(href) ?? false;
  }

  /**
   * Register background warmup work with the unified tiered coordinator when present,
   * falling back to `mb.whenIdle` in standalone harnesses without `warmup-scheduler.js`.
   *
   * @param {"T1" | "T2" | "T3"} tier
   * @param {string} id
   * @param {(ctx: { signal: AbortSignal, generation: number }) => unknown} fn
   * @param {{ priority?: number, scope?: string, timeoutMs?: number }} [options]
   * @returns {() => void}
   */
  function registerWarmup(tier, id, fn, options) {
    const warmup = /** @type {any} */ (window.metabrowser)?.warmup;
    if (typeof warmup?.registerWarmup === "function") {
      return warmup.registerWarmup(tier, id, fn, options);
    }
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const cancelIdle = window.metabrowser?.whenIdle?.(
      () => {
        if (controller?.signal.aborted) {
          return;
        }
        void Promise.resolve(
          fn({
            signal: controller?.signal ?? /** @type {AbortSignal} */ ({ aborted: false }),
            generation: 0,
          }),
        ).catch(() => {});
      },
      { timeout: options?.timeoutMs ?? (tier === "T1" ? 2000 : 3000) },
    );
    return () => {
      controller?.abort();
      cancelIdle?.();
    };
  }

  /**
   * Register T1 shell chrome preloads after `shell-tools` resolves (0 eager startup bytes).
   *
   * @param {{
   *   assets: NonNullable<Window["MetabrowserAssets"]>,
   *   isPullRoute: boolean,
   *   firstViewSettled: boolean,
   *   releaseCatalog: () => void,
   * }} opts
   */
  function scheduleChromeWarmups(opts) {
    const { assets } = opts;
    registerWarmup(
      "T1",
      "chrome:highlight",
      async () => {
        if (/** @type {any} */ (window).METABROWSER_OPTIONAL_ASSETS_SETTLED) {
          return;
        }
        if (/** @type {any} */ (window).METABROWSER_ASSET_BUNDLES?.highlight) {
          await assets.ensureAsset("highlight").catch(() => {});
          return;
        }
        await assets.ensureAsset("mustache").catch(() => {});
      },
      { priority: 30 },
    );
    registerWarmup(
      "T1",
      "chrome:inert-and-links",
      () => {
        /** @type {Promise<unknown>[]} */
        const loads = [assets.ensureAsset("inert-html").catch(() => {})];
        // A plain folder with no GitHub repository identity must never fetch repository-links.
        if (window.METABROWSER_REPOSITORY_CONTEXT) {
          loads.push(assets.ensureAsset("repository-links").catch(() => {}));
        }
        return Promise.all(loads);
      },
      { priority: 20 },
    );
    if (opts.isPullRoute) {
      const scheduleCatalogRelease = () => {
        registerWarmup("T1", "chrome:catalog-release", opts.releaseCatalog, { priority: 15 });
      };
      if (opts.firstViewSettled) {
        scheduleCatalogRelease();
      } else {
        window.addEventListener("metabrowser:first-view-settled", scheduleCatalogRelease, {
          once: true,
        });
      }
    }
  }

  /**
   * Register T2 idle warmup for the top 5 visible root files in `#tab-files`
   * (0 eager startup bytes).
   *
   * @param {{
   *   currentPath: () => string | null,
   *   cacheGeneration?: () => number,
   *   currentPin?: () => string,
   *   isActive: (path: string) => boolean,
   *   isCached: (path: string) => boolean,
   *   hasCleanRetained: (path: string) => boolean,
   *   shouldPrefetch: (item: HTMLElement) => boolean,
   *   extOf: (item: HTMLElement, path: string) => string,
   *   cacheFile: (path: string, data: unknown, etag: string | null, gen: number, pin: string) => void,
   * }} opts
   */
  function scheduleTopRootFilesWarmup(opts) {
    /** @param {string} path @param {any} data @param {AbortSignal} signal */
    async function warmMarkdown(path, data, signal) {
      if (data?.kind !== "markdown" || signal.aborted || !window.metabrowser?.plugins?.load) {
        return;
      }
      try {
        await window.metabrowser.ensureKindAssets("markdown");
        if (signal.aborted) {
          return;
        }
        const plugin = /** @type {any} */ (await window.metabrowser.plugins.load("markdown"));
        if (!signal.aborted) {
          await plugin?.prefetchRender?.({ path, raw: data }, { signal });
        }
      } catch {
        /* best effort */
      }
    }
    registerWarmup(
      "T2",
      "files:top-root-rows",
      async ({ signal }) => {
        const filesPanel = document.getElementById("tab-files");
        if (!filesPanel || signal.aborted) {
          return;
        }
        const startGen = opts.cacheGeneration?.() ?? 0;
        const startPin = opts.currentPin?.() ?? "";
        const isStillValid = () =>
          !signal.aborted &&
          (opts.cacheGeneration?.() ?? 0) === startGen &&
          (opts.currentPin?.() ?? "") === startPin;
        const rows = /** @type {NodeListOf<HTMLElement>} */ (
          filesPanel.querySelectorAll(".tree-item.tree-file")
        );
        /** @type {HTMLElement[]} */
        const candidates = [];
        /** @type {Set<string>} */
        const kindsToWarm = new Set();
        for (const item of rows) {
          if (candidates.length >= 5) {
            break;
          }
          const path = item.dataset.path;
          if (!path || path === opts.currentPath() || opts.isActive(path)) {
            continue;
          }
          if (!opts.shouldPrefetch(item)) {
            continue;
          }
          candidates.push(item);
          const ext = opts.extOf(item, path);
          if (ext === ".md" || ext === ".markdown" || ext === ".mdx") {
            kindsToWarm.add("markdown");
          } else if (ext === ".json" || ext === ".yaml" || ext === ".yml" || ext === ".toml") {
            kindsToWarm.add("structured");
          }
        }
        for (const kind of kindsToWarm) {
          if (!isStillValid()) {
            return;
          }
          try {
            await window.metabrowser?.ensureKindAssets?.(kind);
          } catch {
            /* best effort */
          }
        }
        for (const item of candidates) {
          if (!isStillValid()) {
            return;
          }
          const path = item.dataset.path;
          if (
            !path ||
            path === opts.currentPath() ||
            opts.isCached(path) ||
            opts.hasCleanRetained(path)
          ) {
            continue;
          }
          try {
            const resp = await fetch(`/api/file?path=${encodeURIComponent(path)}`, { signal });
            if (!resp.ok || !isStillValid()) {
              continue;
            }
            const etag = resp.headers?.get("etag") ?? null;
            const data = await resp.json();
            if (!isStillValid() || !data) {
              continue;
            }
            opts.cacheFile(path, data, etag, startGen, startPin);
            if (data.kind === "markdown" && isStillValid()) {
              await warmMarkdown(path, data, signal);
            }
            if (window.METABROWSER_REPOSITORY_CONTEXT && isStillValid()) {
              const hrefForPath = window.MetabrowserNavigationRoute?.href?.({ path });
              if (hrefForPath) {
                await window.metabrowser?.prefetchCounterpart?.(hrefForPath)?.catch?.(() => {});
              }
            }
          } catch {
            if (signal.aborted) {
              return;
            }
          }
        }
      },
      { scope: "files:root", priority: 10 },
    );
  }

  /**
   * Build the pending-tally diagnostic payload (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {any} context
   * @param {any} state
   */
  function collectPendingTallyDiagnostic(context, state) {
    const collect = /** @type {any} */ (window).__metabrowserCollectPendingTallyDiagnostic;
    if (typeof collect !== "function") {
      return {
        diagnostic_id: state.diagnosticId,
        kind: "pending-folder-tallies",
        elapsed_ms: context.elapsedMs,
      };
    }
    return collect(context, state);
  }

  /**
   * Wire pointerdown file-row pre-warming on `#tree-pane` after `shell-tools` loads
   * (0 eager startup bytes).
   *
   * @param {HTMLElement | null} treePane
   * @param {{
   *   eventTargetElement: (e: Event) => Element | null,
   *   currentPath: () => string | null,
   *   isActive: (path: string) => boolean,
   *   clearHoverTimer: () => void,
   *   hasCleanRetained: (path: string) => boolean,
   *   getCached: (path: string) => any,
   *   needsRevalidate: (path: string) => boolean,
   *   shouldPrefetch: (item: HTMLElement) => boolean,
   *   startHoverPrefetch: (path: string) => void,
   *   prefetchCounterpart: (path: string) => void,
   * }} opts
   */
  function wireTreePointerPrefetch(treePane, opts) {
    if (!treePane) {
      return;
    }
    treePane.addEventListener(
      "pointerdown",
      (e) => {
        if (/** @type {PointerEvent} */ (e).button !== 0) {
          return;
        }
        const item = /** @type {HTMLElement | null} */ (
          opts.eventTargetElement(e)?.closest(".tree-item.tree-file")
        );
        const path = item?.dataset.path;
        if (!item || !path || path === opts.currentPath() || opts.isActive(path)) {
          return;
        }
        opts.clearHoverTimer();
        /** @type {any} */ (window.metabrowser)?.warmup?.pauseForNavigation?.("file-pointerdown");
        if (!opts.hasCleanRetained(path)) {
          const cached = opts.getCached(path);
          if (
            cached
              ? cached.kind === "markdown" && !opts.needsRevalidate(path)
              : opts.shouldPrefetch(item)
          ) {
            opts.startHoverPrefetch(path);
          }
        }
        opts.prefetchCounterpart(path);
      },
      true,
    );
  }

  /**
   * Open an issue from Quick Search (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {number} number
   * @param {{
   *   bumpIntent: () => number,
   *   currentIntent: () => number,
   *   snapshotClaim: () => number,
   *   isCurrentClaim: (claim: number) => boolean,
   *   loadIssueHost: () => Promise<any>,
   *   remember: () => void,
   *   revealAgain: () => void,
   * }} opts
   * @returns {Promise<any>}
   */
  async function openQuickSearchIssue(number, opts) {
    if (window.METABROWSER_TREE_SOURCE !== undefined) {
      window.location.assign(`/issue/${number}`);
      return { status: "cancelled" };
    }
    const intent = opts.bumpIntent();
    const claim = opts.snapshotClaim();
    const host = await opts.loadIssueHost();
    const routes = window.MetabrowserIssueRoute;
    if (!routes) {
      return { status: "cancelled" };
    }
    return routes.openQuickSearch(number, host, {
      isStillCurrent: () => intent === opts.currentIntent() && opts.isCurrentClaim(claim),
      remember: opts.remember,
      revealAgain: opts.revealAgain,
    });
  }

  /** @type {WeakMap<HTMLElement, { toggle: () => void }>} */
  const mountedRootDetails = new WeakMap();

  /**
   * Mount the root-details info popover (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {{
   *   details: HTMLElement,
   *   trigger: HTMLElement,
   *   icons: Record<string, string>,
   *   hideTooltipWithin: (el: Element) => void,
   *   externalLinkMenuItems: (url: string, opts: { onCopyResult: (result: string) => void }) => HTMLElement[],
   * }} opts
   * @returns {{ toggle: () => void } | null}
   */
  function mountRootDetails(opts) {
    const existing = mountedRootDetails.get(opts.details);
    if (existing) {
      return existing;
    }
    const { details, trigger, icons, hideTooltipWithin, externalLinkMenuItems } = opts;
    const panel = /** @type {HTMLElement | null} */ (document.querySelector("#root-details-panel"));
    const status = /** @type {HTMLElement | null} */ (
      details.querySelector(".root-details-status")
    );
    if (!panel || !status) {
      return null;
    }
    const actions = details.querySelector(".root-details-actions");
    const revision = details.querySelector(".git-commit-revision[data-revision]");
    const tips = [document.getElementById("header-root-kind"), trigger].map((element) => ({
      element,
      text: element?.dataset.tipText,
    }));
    /** @param {boolean} open */
    const setOpen = async (open) => {
      if (open === !panel.hidden) {
        return;
      }
      panel.hidden = !open;
      trigger.ariaExpanded = String(open);
      for (const { element, text } of tips) {
        if (element && text) {
          if (open) {
            delete element.dataset.tipText;
            hideTooltipWithin(element);
          } else {
            element.dataset.tipText = text;
          }
        }
      }
      const url = details.dataset.repositoryUrl;
      if (!open) {
        status.textContent = "";
        return;
      }
      if (
        !(url && actions && !actions.childElementCount) &&
        !revision?.hasAttribute("data-revision")
      ) {
        return;
      }
      try {
        await window.MetabrowserAssets?.ensureAsset("sdk-views");
        if (panel.hidden) {
          return;
        }
        const commit = revision?.getAttribute("data-revision");
        if (revision && commit) {
          const copy = document.createElement("button");
          copy.className = "icon-btn icon-btn-reveal git-commit-revision-copy";
          copy.type = "button";
          copy.dataset.mbCopy = "text";
          copy.dataset.mbCopyText = commit;
          copy.dataset.mbCopyLabel = copy.dataset.tipText = "Copy revision";
          copy.setAttribute("aria-label", "Copy revision");
          copy.innerHTML = icons.copy ?? "";
          window.metabrowser.ownDelegate(copy);
          revision.append(copy);
          revision.removeAttribute("data-revision");
        }
        if (!url || !actions || actions.childElementCount) {
          return;
        }
        const items = externalLinkMenuItems(url, {
          onCopyResult: (result) => {
            status.textContent = result === "copied" ? "Link copied" : "Copy failed";
          },
        });
        for (const item of items) {
          item.removeAttribute("role");
          item.removeAttribute("tabindex");
          item.setAttribute("aria-describedby", "root-repository-url");
        }
        actions.append(...items);
        actions.removeAttribute("hidden");
      } catch (error) {
        console.warn("Could not load repository link actions", error);
        status.textContent = "Repository link actions are unavailable.";
      }
    };
    const dismissal = window.metabrowser.menus?.dismissible({
      name: "root-details-panel",
      trigger,
      inside: (node) => panel.contains(node),
      isOpen: () => !panel.hidden,
      close: () => void setOpen(false),
    });
    const toggle = () => {
      void setOpen(Boolean(panel.hidden));
      dismissal?.[panel.hidden ? "closed" : "opened"]();
    };
    trigger.addEventListener("click", toggle);
    const handle = { toggle };
    mountedRootDetails.set(details, handle);
    return handle;
  }

  /**
   * Check whether *path* has a clean retained surface in `MetabrowserSurfaceStore`
   * (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {string} path
   * @param {{
   *   store: any,
   *   isActive: boolean,
   *   needsRevalidate: boolean,
   *   hasCached: boolean,
   *   etag: string | null,
   * }} opts
   */
  function hasCleanRetainedFile(path, opts) {
    const rt = window.MetabrowserSurfaceStore;
    if (!rt || !path || opts.isActive || opts.needsRevalidate) {
      return false;
    }
    const e = opts.store?.acquire(rt.fileSurfaceKey(path));
    return Boolean(
      e &&
        !e.validator.revalidateFile &&
        !e.validator.rerenderRequired &&
        e.validator.sourceScope === rt.fileSurfaceScope() &&
        e.validator.trustMode === rt.currentTrustMode() &&
        (opts.hasCached ? e.validator.etag === opts.etag : e.kind === "folder"),
    );
  }

  /**
   * Whether the Files tab is already on a clean, unfiltered root home state whose
   * retained root surface can be resumed directly (0 eager startup bytes).
   *
   * @param {{
   *   filterOpenMenu: unknown,
   *   filterDrawerOpen: boolean,
   *   treeExpandedDirty: boolean,
   *   filterState: any,
   *   usesRecent: boolean,
   *   usesGrouped: boolean,
   *   cleanRoot: unknown,
   * }} opts
   */
  function isFilesTreeCleanHome(opts) {
    if (
      opts.filterOpenMenu !== null ||
      opts.filterDrawerOpen ||
      opts.treeExpandedDirty ||
      !opts.filterState ||
      opts.usesRecent ||
      opts.usesGrouped ||
      !opts.cleanRoot
    ) {
      return false;
    }
    const current = opts.filterState.get();
    const defaults = opts.filterState.DEFAULTS;
    return (
      Object.keys(defaults).every(
        (key) => JSON.stringify(current[key]) === JSON.stringify(defaults[key]),
      ) && document.getElementById("tab-files")?.querySelector(".tree-item") !== null
    );
  }

  /**
   * Select a view tab while pausing background warmups until any deferred mount settles
   * (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {HTMLElement} bar
   * @param {string} tabId
   * @param {(warmup: any, pauseGen: number | undefined) => void} resumeIfCurrent
   */
  function selectPreviewTabWithWarmup(bar, tabId, resumeIfCurrent) {
    const warmup = /** @type {any} */ (window.metabrowser)?.warmup;
    const pauseGen = warmup?.pauseForNavigation?.("selectPreviewTab");
    const host = bar?.parentElement;
    let hasDeferredMount = false;
    if (host) {
      for (const content of host.querySelectorAll(":scope > [data-tab-content]")) {
        if (
          /** @type {HTMLElement} */ (content).dataset.tabContent === tabId &&
          typeof (/** @type {any} */ (content)._metabrowserMount) === "function"
        ) {
          hasDeferredMount = true;
          break;
        }
      }
    }
    try {
      const selected = window.MetabrowserViewComposition.selectTab(bar, tabId);
      if (!selected) {
        resumeIfCurrent(warmup, pauseGen);
      } else if (!hasDeferredMount) {
        if (typeof requestAnimationFrame === "function") {
          requestAnimationFrame(() => resumeIfCurrent(warmup, pauseGen));
        } else {
          queueMicrotask(() => resumeIfCurrent(warmup, pauseGen));
        }
      }
      return selected;
    } catch (error) {
      resumeIfCurrent(warmup, pauseGen);
      throw error;
    }
  }

  /** @type {WeakSet<HTMLElement>} */
  const mountedSettingsMenus = new WeakSet();

  /**
   * Wire the settings gear menu popover (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {boolean} [openImmediately]
   */
  function mountSettingsMenu(openImmediately = false) {
    const wrap = document.getElementById("settings-control");
    const btn = document.getElementById("settings-btn");
    const menu = document.getElementById("settings-menu");
    if (!wrap || !btn || !menu) {
      return;
    }
    if (mountedSettingsMenus.has(wrap)) {
      if (openImmediately) {
        btn.click();
      }
      return;
    }
    mountedSettingsMenus.add(wrap);
    const isOpen = () => wrap.getAttribute("aria-expanded") === "true";
    /** @param {boolean} open */
    const setOpen = (open) => {
      wrap.setAttribute("aria-expanded", open ? "true" : "false");
      menu.hidden = !open;
      if (open) {
        /** @type {any} */ (window).__metabrowserPositionSettingsMenu?.();
      }
    };
    const dismissal = window.metabrowser.menus?.dismissible({
      name: "settings-menu",
      trigger: btn,
      inside: (node) => wrap.contains(node) || menu.contains(node),
      isOpen,
      close: () => setOpen(false),
    });
    const toggle = () => {
      if (isOpen()) {
        setOpen(false);
        dismissal?.closed();
        return;
      }
      // E1: Always trigger ensureAsset("settings-menu") so sibling assets
      // (remote-images.js, diff-settings.js) load even when shell-tools
      // already loaded fontset-switch.js.
      const load = window.MetabrowserAssets?.ensureAsset("settings-menu");
      const openMenu = () => {
        setOpen(true);
        dismissal?.opened();
      };
      if (/** @type {any} */ (window).__metabrowserSettingsMenuWired || !load) {
        openMenu();
      } else {
        void Promise.resolve(load).then(openMenu, openMenu);
      }
    };
    btn.addEventListener("click", toggle);
    if (openImmediately) {
      toggle();
    }
  }

  /**
   * Create the shell's issue-page host (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {any} routes
   * @param {any} deps
   */
  function createIssuePageHost(routes, deps) {
    return routes.createShellHost({
      sdk: window.metabrowser,
      isCurrent: deps.isCurrent,
      claim: deps.claim,
      renderHtml: deps.renderHtml,
      renderNode: deps.renderNode,
      beginNavigation: deps.beginNavigation,
      endNavigation: deps.endNavigation,
      stageNode: deps.stageNode,
      showLoadFailure: deps.showLoadFailure,
      getSurfaceStore: deps.getSurfaceStore,
      onNavigate: (/** @type {string} */ mode, /** @type {string} */ href) => {
        deps.flushPullPage();
        deps.bumpMainTabIntent();
        window.history[mode === "push" ? "pushState" : "replaceState"](null, "", href);
        deps.rememberTab();
        void deps.revealTab(mode === "push" ? "open" : "nav");
        window.MetabrowserPullsNav?.routeChanged();
      },
    });
  }

  /**
   * Finish deferred shell-tools initialization after keyboard and quick-search setup
   * (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {{
   *   assets: NonNullable<Window["MetabrowserAssets"]>,
   *   mainTabs: any,
   *   isPullRoute: boolean,
   *   firstViewSettled: () => boolean,
   *   releaseCatalog: () => void,
   *   treePane: HTMLElement | null,
   *   pointerPrefetchOpts: Parameters<typeof wireTreePointerPrefetch>[1],
   *   scheduleTopRootFilesWarmup: () => void,
   * }} opts
   */
  async function finishShellToolsInit(opts) {
    mountSettingsMenu(false);
    window.MetabrowserPullsNav?.init().catch((error) => {
      console.error("metabrowser pulls tab: init failed", error);
    });
    window.MetabrowserIssuesNav?.init().catch((error) => {
      console.error("metabrowser issues tab: init failed", error);
    });
    await window.MetabrowserGitPanel?.init();
    await opts.mainTabs?.finishGitDiscovery();
    document.documentElement.dataset.shellToolsReady = "true";
    wireTreePointerPrefetch(opts.treePane, opts.pointerPrefetchOpts);
    scheduleChromeWarmups({
      assets: opts.assets,
      isPullRoute: opts.isPullRoute,
      firstViewSettled: opts.firstViewSettled(),
      releaseCatalog: opts.releaseCatalog,
    });
    if (opts.firstViewSettled()) {
      opts.scheduleTopRootFilesWarmup();
    }
  }

  /**
   * Prefetch pending visible subtrees in bounded parallel lanes
   * (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {Array<{ path: string, group: string }>} paths
   * @param {(path: string, group: string) => Promise<unknown>} fetchSubtree
   * @param {number} maxConcurrent
   */
  async function prefetchPendingSubtrees(paths, fetchSubtree, maxConcurrent) {
    let next = 0;
    const worker = async () => {
      while (next < paths.length) {
        const { path, group } = paths[next];
        next += 1;
        try {
          await fetchSubtree(path, group);
        } catch {
          // Best-effort: a failed warm-up costs nothing, and the expansion
          // that needs this folder reports its own failure.
        }
      }
    };
    const lanes = Math.min(maxConcurrent, paths.length);
    await Promise.all(Array.from({ length: lanes }, worker));
  }

  /**
   * Grouping-menu prefetch helpers (non-eager shell-tools helpers, 0 startup bytes).
   *
   * @param {Element} row
   * @param {any} treeFilterModel
   * @param {() => any} currentFilterSnapshot
   * @param {() => any} treeFilterSizeFloors
   */
  function groupingRowPrefetchUrl(
    row,
    treeFilterModel,
    currentFilterSnapshot,
    treeFilterSizeFloors,
  ) {
    return treeFilterModel.groupPrefetchUrl(
      row.hasAttribute("data-chip-any") ? "none" : row.getAttribute("data-chip-value") || "",
      currentFilterSnapshot(),
      treeFilterSizeFloors(),
    );
  }

  /** @returns {string | null} */
  function focusedGroupingValue() {
    const row = document.activeElement?.closest?.(
      '#filter-group-menu .chip-menu-item[data-chip-key="group"]',
    );
    if (!row) {
      return null;
    }
    return row.hasAttribute("data-chip-any") ? "none" : row.getAttribute("data-chip-value");
  }

  /**
   * @param {Event} event
   * @param {any} opts
   */
  function prefetchPressedGrouping(event, opts) {
    const row = /** @type {Element | null} */ (event.target)?.closest?.(
      '#filter-group-menu .chip-menu-item[data-chip-key="group"]',
    );
    const url = row
      ? groupingRowPrefetchUrl(
          row,
          opts.treeFilterModel,
          opts.currentFilterSnapshot,
          opts.treeFilterSizeFloors,
        )
      : null;
    if (url) {
      opts.groupsPrefetch.want(url);
    }
  }

  /**
   * @param {string} key
   * @param {string | null} value
   * @param {any} opts
   */
  function restOnGroupingRow(key, value, opts) {
    if (key !== "group") {
      return;
    }
    const url = opts.treeFilterModel.groupPrefetchUrl(
      value ?? "none",
      opts.currentFilterSnapshot(),
      opts.treeFilterSizeFloors(),
    );
    opts.groupsPrefetch.rest(url, () => focusedGroupingValue() === (value ?? "none"));
  }

  /**
   * Mount the nav-collapse shell controller once `shell-tools` has loaded
   * (non-eager shell-tools helper, 0 startup bytes).
   *
   * @param {(event: MouseEvent) => void} onEarlyClick
   * @param {() => void} closeFilterMenu
   */
  function mountNavCollapse(onEarlyClick, closeFilterMenu) {
    return (
      window.MetabrowserNavCollapse?.mountShell?.({
        onEarlyClick,
        onHide: () => {
          closeFilterMenu();
          /** @type {HTMLElement | null} */ (
            document.querySelector(".root-details-trigger[aria-expanded=true]")
          )?.click();
          window.MetabrowserSourceRefSelector?.mounted()?.close();
        },
      }) ?? null
    );
  }

  window.MetabrowserMainTabs = /** @type {any} */ (
    Object.freeze({
      create,
      openRoute: openShellRoute,
      REVEAL_ROUTES,
      landingRoute: landingRouteFor,
      revealPlan,
      tabAtAddress,
      scheduleChromeWarmups,
      scheduleTopRootFilesWarmup,
      collectPendingTallyDiagnostic,
      wireTreePointerPrefetch,
      openQuickSearchIssue,
      mountRootDetails,
      hasCleanRetainedFile,
      isFilesTreeCleanHome,
      selectPreviewTabWithWarmup,
      mountSettingsMenu,
      createIssuePageHost,
      finishShellToolsInit,
      prefetchPendingSubtrees,
      prefetchPressedGrouping,
      restOnGroupingRow,
      mountNavCollapse,
    })
  );
})();
