// Browserless session: the Issues tab's host (`static/issues-nav.js`), route state machine
// (`static/issue-route.js`), and canonical issue state module (`builtin_plugins/github/issue-state.js`).
//
// Runs the production browser modules directly in Node and prints deterministic JSON pinned
// by tests/golden/cli-ui-issues-nav.tryscript.md.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

function loadClassicScript(context, filename) {
  const fullPath = path.join(staticDir, filename);
  const source = fs.readFileSync(fullPath, "utf8");
  vm.runInContext(source, context, { filename: fullPath });
}

async function main() {
  const context = vm.createContext({
    AbortController,
    Array,
    Boolean,
    console,
    Date,
    Error,
    Map,
    Math,
    Number,
    Object,
    Promise,
    RegExp,
    Set,
    String,
    Symbol,
    TypeError,
    URL,
    URLSearchParams,
    setTimeout,
    clearTimeout,
    window: {},
    document: {
      addEventListener() {},
      removeEventListener() {},
      querySelector() {
        return null;
      },
      getElementById() {
        return null;
      },
    },
    navigator: { platform: "MacIntel", userAgent: "" },
  });
  context.window = context;

  loadClassicScript(context, "keyboard-shortcuts.js");
  loadClassicScript(context, "issue-route.js");
  loadClassicScript(context, "issues-nav.js");

  const routes = context.MetabrowserIssueRoute;
  const issuesNav = context.MetabrowserIssuesNav;
  const shortcutsRuntime = context.MetabrowserKeyboardShortcuts;

  // 1. Issue route codec and history state machine.
  const routeChecks = {
    issuesHrefDefault: routes.issuesHref(),
    issuesHrefClosed: routes.issuesHref("closed"),
    issuesHrefAll: routes.issuesHref("all"),
    issueHref42: routes.issueHref(42),
    parseIssuesDefault: routes.parseIssues("/issues", ""),
    parseIssuesClosed: routes.parseIssues("/issues", "?state=closed"),
    parseIssuesInvalidState: routes.parseIssues("/issues", "?state=bogus"),
    parseIssuesOther: routes.parseIssues("/pulls", ""),
    parseIssue42: routes.parseIssue("/issue/42"),
    parseIssueTrailingSlash: routes.parseIssue("/issue/42/"),
    parseIssueZero: routes.parseIssue("/issue/0"),
    parseIssueSubpath: routes.parseIssue("/issue/42/comments"),
    historyListFromNone: routes.issueHistoryAction("/issues", null, false),
    historyListAlreadyList: routes.issueHistoryAction("/issues", "list", false),
    historyIssueFromList: routes.issueHistoryAction("/issue/12", "list", false),
    historyIssueSame: routes.issueHistoryAction("/issue/12", 12, false),
    historyHeldTarget: routes.issueHistoryAction("/issue/12", null, true),
  };

  const eq = (actual, expected) => assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected);
  assert.equal(routeChecks.issuesHrefDefault, "/issues");
  assert.equal(routeChecks.issuesHrefClosed, "/issues?state=closed");
  assert.equal(routeChecks.issueHref42, "/issue/42");
  eq(routeChecks.parseIssuesDefault, { state: "open" });
  eq(routeChecks.parseIssuesClosed, { state: "closed" });
  eq(routeChecks.parseIssuesInvalidState, { state: "open" });
  assert.equal(routeChecks.parseIssuesOther, null);
  eq(routeChecks.parseIssue42, { number: 42 });
  eq(routeChecks.parseIssueTrailingSlash, { number: 42 });
  assert.equal(routeChecks.parseIssueZero, null);
  assert.equal(routeChecks.parseIssueSubpath, null);
  eq(routeChecks.historyListFromNone, { action: "list" });
  assert.equal(routeChecks.historyListAlreadyList, null);
  eq(routeChecks.historyIssueFromList, { action: "mount", number: 12 });
  assert.equal(routeChecks.historyIssueSame, null);
  assert.equal(routeChecks.historyHeldTarget, null);

  // 2. createIssuePageHost lifecycle.
  const hostLog = [];
  let hostClaim = 0;
  let hostPath = "/view/";
  const pageHost = routes.createIssuePageHost({
    claim: () => ++hostClaim,
    isCurrent: (c) => c === hostClaim,
    mount: async (c, route) => {
      hostLog.push(`mount:issue:${route.number}:c${c}`);
      return { dispose: () => hostLog.push(`dispose:issue:${route.number}:c${c}`) };
    },
    mountList: async (c) => {
      hostLog.push(`mount:list:c${c}`);
      return { dispose: () => hostLog.push(`dispose:list:c${c}`) };
    },
    pathname: () => hostPath,
    pushHref: (href) => {
      hostPath = href;
      hostLog.push(`push:${href}`);
    },
    replaceHref: (href) => {
      hostPath = href;
      hostLog.push(`replace:${href}`);
    },
  });
  await pageHost.showList();
  assert.equal(pageHost.shown(), "list");
  await pageHost.open({ number: 101 });
  assert.equal(pageHost.shown(), 101);
  assert.equal(hostPath, "/issue/101");
  pageHost.dispose();
  assert.equal(pageHost.shown(), null);

  // 2b. Superseding an unready /issue/<n> settles the earlier show() promise cleanly (A4).
  {
    let supersedeClaim = 0;
    let disposedPending = 0;
    let supersedeHost = null;
    supersedeHost = routes.createIssuePageHost({
      claim: () => {
        supersedeHost?.release();
        return ++supersedeClaim;
      },
      isCurrent: (c) => c === supersedeClaim,
      mount: async () => {
        let disposed = false;
        let resolveReady = () => {};
        const ready = new Promise((resolve) => {
          resolveReady = resolve;
        });
        return {
          ready,
          cancelPending: () => resolveReady(),
          dispose: () => {
            if (disposed) {
              return;
            }
            disposed = true;
            disposedPending += 1;
            resolveReady();
          },
        };
      },
      mountList: async () => ({ ready: Promise.resolve(), dispose() {} }),
      pathname: () => "/issues",
      pushHref() {},
      replaceHref() {},
    });
    const first = supersedeHost.show({ number: 77 });
    await new Promise((resolve) => setImmediate(resolve));
    const second = supersedeHost.showList();
    const [firstResult, secondResult] = await Promise.all([first, second]);
    eq(firstResult, { status: "cancelled" });
    eq(secondResult, { status: "opened" });
    assert.equal(disposedPending, 1);
    assert.equal(supersedeHost.shown(), "list");
    supersedeHost.dispose();
  }

  // 3. issuesNav address & tab resolution.
  const addresses = [
    ["/issues", "", "files"],
    ["/issues", "?state=closed", "issues"],
    ["/issue/101", "", "pulls"],
    ["/view/README.md", "", "issues"],
    ["/view/README.md", "", "files"],
    ["/pulls", "", "issues"],
  ].map(([pathname, search, active]) => ({
    pathname,
    search,
    active,
    parsed: issuesNav.issueAddress(routes, pathname, search),
    tab: issuesNav.tabForAddress(routes, pathname, search, active),
  }));

  // 4. createIssuesNav mount, filter URL sync, keyboard scope, and has_issues_enabled=false removal.
  const navLog = [];
  let loc = { pathname: "/issues", search: "" };
  let activeTab = "issues";
  let capturedHost = null;
  let registeredPanel = null;
  const nav = issuesNav.createIssuesNav({
    routes,
    location: () => loc,
    pushHref: (href) => {
      const [p, q = ""] = href.split("?");
      loc = { pathname: p, search: q ? `?${q}` : "" };
      navLog.push(`pushHref:${href}`);
    },
    activeTab: () => activeTab,
    registerPanel: (panel) => {
      registeredPanel = panel;
      navLog.push(`register:${panel.id}`);
    },
    removePanel: (panelId) => {
      navLog.push(`remove:${panelId}`);
      if (activeTab === panelId) {
        activeTab = "files";
      }
    },
    activate: (panelId) => {
      activeTab = panelId;
      navLog.push(`activate:${panelId}`);
    },
    loadView: async (kind) => ({
      render: async (_container, ctx) => {
        capturedHost = ctx.issuesNav;
        navLog.push(`render:${kind}:filter=${ctx.issuesNav.filter}`);
        return {
          setShown: (v) => navLog.push(`setShown:${v}`),
          setCurrent: (n, opts) => navLog.push(`setCurrent:${n}:${opts?.preserveScroll === true}`),
          setFilter: (f) => navLog.push(`setFilter:${f}`),
          home: () => navLog.push("home"),
          move: (d) => {
            navLog.push(`move:${d}`);
            return true;
          },
          edge: (e) => {
            navLog.push(`edge:${e}`);
            return true;
          },
          activateRow: () => {
            navLog.push("activateRow");
            return true;
          },
          released: () => navLog.push("released"),
          dispose: () => navLog.push("disposeView"),
        };
      },
    }),
    container: () => ({ querySelector: () => null }),
    scrollRoot: () => null,
    openIssue: async (route) => {
      navLog.push(`openIssue:${route.number}`);
    },
    pageFor: () => null,
    schedulePrefetch: (cb) => {
      navLog.push("schedulePrefetch");
      return () => {
        void cb;
        navLog.push("cancelPrefetch");
      };
    },
    cancelPrefetch: (cancel) => cancel(),
    showFailure: () => navLog.push("showFailure"),
    onDisabled: () => navLog.push("onDisabled"),
  });

  nav.start();
  await new Promise((resolve) => setImmediate(resolve));
  assert.ok(capturedHost !== null, "view rendered with issuesNav host");
  assert.ok(registeredPanel !== null, "panel registered");

  capturedHost.filterChanged("closed");
  assert.equal(loc.search, "?state=closed");
  assert.equal(nav.overviewHref(), "/issues?state=closed");

  // Sidebar state toggle on a filtered `/issues?...` preserves q, facets, and density.
  loc = { pathname: "/issues", search: "?q=crash&label=bug&density=compact" };
  nav.routeChanged();
  capturedHost.filterChanged("closed");
  assert.equal(loc.search, "?state=closed&q=crash&label=bug&density=compact");
  assert.equal(nav.overviewHref(), "/issues?state=closed");

  // Regression: when main-pane filter drifts without changing `lastPlace`, returning to `/issues`
  // still calls `handle.setFilter("open")` instead of skipping on `place === lastPlace`.
  {
    let liveFilter = "open";
    const setFilterCalls = [];
    let regLoc = { pathname: "/issues", search: "" };
    const regNav = issuesNav.createIssuesNav({
      routes,
      location: () => regLoc,
      pushHref: (href) => {
        const [p, q = ""] = href.split("?");
        regLoc = { pathname: p, search: q ? `?${q}` : "" };
      },
      activeTab: () => "issues",
      registerPanel: () => {},
      removePanel: () => {},
      activate: () => {},
      loadView: async () => ({
        render: async () => ({
          currentFilter: () => liveFilter,
          setShown: () => {},
          setCurrent: () => {},
          setFilter: (f) => {
            setFilterCalls.push(f);
            liveFilter = f;
          },
          home: () => {},
          move: () => false,
          edge: () => false,
          activateRow: () => false,
          released: () => {},
          dispose: () => {},
        }),
      }),
      container: () => ({ querySelector: () => null }),
      scrollRoot: () => null,
      openIssue: async () => {},
      pageFor: () => null,
      schedulePrefetch: () => () => {},
      cancelPrefetch: (cancel) => cancel(),
      showFailure: () => {},
      onDisabled: () => {},
    });
    regNav.start();
    await new Promise((resolve) => setImmediate(resolve));
    regNav.routeChanged();
    liveFilter = "closed";
    regNav.routeChanged();
    assert.deepEqual(setFilterCalls, ["open"]);
    assert.equal(regNav.overviewHref(), "/issues");
    regNav.dispose();
  }

  // Home delegates to the panel handle's `home()` and resets overviewHref() to `/issues`.
  registeredPanel.home();
  assert.equal(nav.overviewHref(), "/issues");

  // Keyboard bindings via real registry.
  const listeners = new Map();
  const fakeDoc = {
    addEventListener(type, fn) {
      listeners.set(type, fn);
    },
    removeEventListener(type) {
      listeners.delete(type);
    },
  };
  const registry = shortcutsRuntime.create({ document: fakeDoc });
  const unregisters = issuesNav.registerKeys(nav, registry);
  const deactivate = registry.activateScope("issue-rows");
  const keyDown = listeners.get("keydown");
  assert.equal(typeof keyDown, "function");
  for (const key of ["j", "k", "Home", "End", "Enter"]) {
    keyDown({
      key,
      ctrlKey: false,
      metaKey: false,
      altKey: false,
      shiftKey: false,
      repeat: false,
      defaultPrevented: false,
      target: null,
      preventDefault() {
        this.defaultPrevented = true;
      },
    });
  }
  deactivate();
  for (const fn of unregisters) {
    fn();
  }
  registry.dispose();

  // Trigger cold discovery of has_issues_enabled === false -> cleanly removes tab, zero error flash.
  capturedHost.onIssuesDisabled();
  assert.equal(nav.isDisabled(), true);
  assert.equal(activeTab, "files");

  // Regression (B5): issue-route open() must join an in-flight mount for the same issue
  // without pushing a duplicate history entry, and flush outgoing page before pushHref.
  {
    let claimCounter = 0;
    let pathname = "/issues";
    const events = [];
    let releaseMount = null;
    const host = routes.createIssuePageHost({
      claim: () => ++claimCounter,
      isCurrent: (c) => c === claimCounter,
      pathname: () => pathname,
      pushHref: (href) => {
        events.push(`push:${href}`);
        pathname = href;
      },
      replaceHref: (href) => {
        events.push(`replace:${href}`);
        pathname = href;
      },
      mount: async (_claim, route) => {
        events.push(`mount:${route.number}`);
        await new Promise((resolve) => {
          releaseMount = resolve;
        });
        return {
          flush: () => events.push(`flush:${route.number}`),
          dispose: () => {},
        };
      },
      mountList: async () => ({ dispose: () => {} }),
    });
    const first = host.open({ number: 42 });
    const second = host.open({ number: 42 });
    releaseMount();
    const [r1, r2] = await Promise.all([first, second]);
    assert.equal(r1.status, "opened");
    assert.equal(r2.status, "opened");
    assert.deepEqual(events, ["push:/issue/42", "mount:42"]);
  }

  // 5. issue-state.js canonical 3-way state derivation and listed state cache.
  const issueState = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/github/issue-state.js")).href
  );
  const derivedStates = {
    open: issueState.displayIssueState({ state: "open" }),
    openReopened: issueState.displayIssueState({ state: "OPEN", state_reason: "reopened" }),
    closedCompleted: issueState.displayIssueState({ state: "closed", state_reason: "completed" }),
    closedNullReason: issueState.displayIssueState({ state: "closed", state_reason: null }),
    closedNotPlanned: issueState.displayIssueState({
      state: "closed",
      state_reason: "not_planned",
    }),
    closedDuplicate: issueState.displayIssueState({ state: "closed", state_reason: "duplicate" }),
    camelNotPlanned: issueState.displayIssueState({ state: "closed", stateReason: "NOT_PLANNED" }),
  };
  assert.deepEqual(derivedStates, {
    open: "open",
    openReopened: "open",
    closedCompleted: "completed",
    closedNullReason: "completed",
    closedNotPlanned: "not_planned",
    closedDuplicate: "not_planned",
    camelNotPlanned: "not_planned",
  });

  issueState.noteListedIssues("https://github.com/octo/demo", "open", [
    { number: 101, state: "open", updatedAt: "2026-09-16T18:00:00Z", title: "Add Issues tab" },
  ]);
  const cachedOpen = issueState.listedIssueState("https://github.com/octo/demo", 101);
  const cachedAnywhere = issueState.listedIssueAnywhere(101);
  assert.deepEqual(cachedOpen, {
    state: "open",
    updatedAt: "2026-09-16T18:00:00Z",
    title: "Add Issues tab",
  });
  assert.deepEqual(cachedAnywhere, cachedOpen);
  // An open list answer that omits #101 forgets it as no longer open.
  issueState.noteListedIssues("https://github.com/octo/demo", "open", []);
  assert.equal(issueState.listedIssueState("https://github.com/octo/demo", 101), null);

  process.stdout.write(
    `${JSON.stringify(
      {
        routeChecks,
        hostLog,
        addresses,
        navLog,
        issueStates: issueState.ISSUE_STATES,
        derivedStates,
      },
      null,
      2,
    )}\n`,
  );
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
