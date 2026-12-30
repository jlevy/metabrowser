// Browserless session: Back and Forward across a page's file and commit entries.
//
// A commit owns the URL while it is shown, and a file opened in-page over it pushes an
// entry. Back onto the commit's entry changed the URL and left the file showing, because
// the navigation controller holds no target for a /commit/ address and leaves the pane to
// the Git panel, which only restored a commit when the page loaded (mb-y1p5). A short
// commit ID in an address, separately, said only that the commit could not be loaded.
//
// Switching to Commits names no commit, and lands on the newest one (mb-7jeb): the tab's
// neutral history entry waits for the first page of history, keeps the pane it found until
// the commit is ready, and is replaced by the newest commit's address. An address that
// names a commit wins, a return after an older commit lands on the newest again, and an
// empty history selects nothing.
//
// navigation.js, git-panel.js, and the modules it reads are production and load whole, and
// the preview pane's ownership is navigation.js's own lifecycle. The shell's
// applyNavigationTarget, revealAddressedItem, and isGitHistoryLanding are lifted verbatim
// from app.js, which cannot load without a document. What it calls to open a file claims the pane and names
// the file, which is all this session asks of a file. `history` and `location` are this
// file's, and the routes answer what the transcripts in cli-api-git.tryscript.md pin.
//
// Each step prints the address, what the pane shows and who owns it, which nav panel is
// active, and the commit requests it made. Exits 1 on a failed invariant.
//
// `options` is what the server does next, and a step may change it: `behind` the entries
// behind the first address, `gateHeldDuringInit` a repository gate that answers only at
// `catchUp`, `notARepository` and `gateFailures` what it answers, `commitRequestsFail`
// a commit route the network cannot reach, `emptyHistory` and `logFails` what the history
// route answers, and `scroller` the navigation's scroll owner. `panel` gives the Commits
// tab a panel of its own, `#tab-git`, which git-panel.js draws its rows in, and `commits`
// and `more` make its first page of history that many commits, with more after them.
//
// A commit's address reveals its row once the history read holds it (git-panel.js,
// `revealWaitingCommit`, docs/design-system.md, "Navigation Reveals the Item"): those steps
// give the panel its rows, and print where the shared scroller is, whether the commit's
// row is mounted and selected, and which rows were scrolled into view.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const appSource = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");

const COMMIT_A = "a".repeat(40);
const COMMIT_B = "b".repeat(40);
const ABSENT = "0".repeat(40);
const SHORT = "aaaaaaa";

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

class StandIn {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.connectedRoot = false;
    this.className = "";
    this.dataset = {};
    // A bag of properties, with the CSSOM methods the Git panel calls on its rows.
    this.style = {
      setProperty(name, value) {
        this[name] = value;
      },
      getPropertyValue(name) {
        return this[name] ?? "";
      },
      removeProperty(name) {
        delete this[name];
      },
    };
    this.attributes = {};
    this.textContent = "";
    this.markup = "";
  }
  get innerHTML() {
    return this.markup;
  }
  set innerHTML(value) {
    this.replaceChildren();
    this.markup = String(value);
  }
  get isConnected() {
    return this.connectedRoot || Boolean(this.parentNode?.isConnected);
  }
  append(...children) {
    for (const child of children) {
      this.appendChild(child);
    }
  }
  appendChild(child) {
    if (typeof child === "string") {
      const text = new StandIn("#text");
      text.textContent = child;
      child = text;
    }
    child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  insertBefore(child, before) {
    if (typeof child === "string") {
      const text = new StandIn("#text");
      text.textContent = child;
      child = text;
    }
    child.remove();
    child.parentNode = this;
    const index = before === null ? this.children.length : this.children.indexOf(before);
    this.children.splice(index < 0 ? this.children.length : index, 0, child);
    return child;
  }
  replaceChildren(...children) {
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    this.markup = "";
    this.append(...children);
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name] ?? null;
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }
  /** The class names, read from and written to `className`, as the Git panel's rows use them. */
  get classList() {
    const names = () => this.className.split(/\s+/).filter(Boolean);
    const list = {
      add: (...added) => {
        this.className = [...new Set([...names(), ...added])].join(" ");
      },
      remove: (...removed) => {
        this.className = names()
          .filter((name) => !removed.includes(name))
          .join(" ");
      },
      contains: (name) => names().includes(name),
      toggle: (name, force) => {
        const on = force ?? !names().includes(name);
        if (on) {
          list.add(name);
        } else {
          list.remove(name);
        }
        return on;
      },
    };
    return list;
  }
  addEventListener() {}
  removeEventListener() {}
  /** Nothing in these landings may move focus: counted, so a read can say so. */
  focus() {
    StandIn.focusMoves += 1;
  }
  /** A row brought into view: recorded, since the stand-in scroller has no layout to move. */
  scrollIntoView() {
    StandIn.scrolled.push(this.dataset.revision ?? this.className);
  }
  contains(node) {
    for (let at = node; at; at = at.parentNode) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  matches(selector) {
    return matchesCompound(this, selector);
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((node) => node !== this);
      this.parentNode = null;
    }
  }
  /** Whether this is the Commits tab's own panel or inside it (`options.panel`). */
  inPanel() {
    return StandIn.panel?.contains(this) === true;
  }
  /** Every element below this one, in document order. */
  descendants() {
    return this.children.flatMap((child) => [child, ...child.descendants()]);
  }
  /**
   * What the commit's stage needs: a stable child host with real connection ownership. In
   * the Commits panel, the rows and list the panel draws there, by one compound selector.
   */
  querySelector(selector) {
    if (selector !== ".git-commit-diff") {
      return this.inPanel()
        ? (this.descendants().find((node) => matchesCompound(node, selector)) ?? null)
        : null;
    }
    if (!this.markup.includes("git-commit-diff")) {
      return null;
    }
    let host = this.children.find((child) => child.className === "git-commit-diff");
    if (!host) {
      host = new StandIn();
      host.className = "git-commit-diff";
      this.appendChild(host);
    }
    return host;
  }
  querySelectorAll(selector) {
    return this.inPanel()
      ? this.descendants().filter((node) => matchesCompound(node, selector))
      : [];
  }
}
StandIn.focusMoves = 0;
StandIn.scrolled = [];
/** The Commits tab's panel of the page being read, when it has one (`options.panel`). */
StandIn.panel = null;

/**
 * Whether *node* matches one compound selector of classes and attributes, the only kind the
 * Git panel queries its rows with: `.git-graph-row[data-ordinal="3"]`, `.git-graph-list`.
 */
function matchesCompound(node, selector) {
  const parts = selector.match(/\.[\w-]+|\[[\w-]+(?:="[^"]*")?\]/g) ?? [];
  assert(parts.join("") === selector, `the stand-in panel cannot match ${selector}`);
  return parts.every((part) => {
    if (part.startsWith(".")) {
      return node.classList.contains(part.slice(1));
    }
    const [, name, value] = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(part);
    const key = name
      .slice("data-".length)
      .replace(/-(\w)/g, (_dash, letter) => letter.toUpperCase());
    const actual = name.startsWith("data-")
      ? (node.dataset[key] ?? node.attributes[name])
      : node.attributes[name];
    return value === undefined ? actual !== undefined : String(actual) === value;
  });
}

/** A linear history of *count* commits, newest first, the first of them COMMIT_B. */
function longHistory(count) {
  return Array.from({ length: count }, (_unused, at) =>
    at === 0 ? COMMIT_B : `c${at.toString(16).padStart(39, "0")}`,
  );
}

/** One page: its history, its pane, and a server that answers the Git routes. */
async function createPage(start, options = {}) {
  const log = [];
  // The comparisons the diff's data hook was asked for, apart from `log`, which holds the
  // commit requests every step prints.
  const comparisons = [];
  let repositoryReads = 0;
  let historyReads = 0;
  const shown = { pane: "nothing", navPanel: "files" };
  const preview = new StandIn();
  preview.connectedRoot = true;
  // The Commits tab's panel, which main-tabs.js shows only while Commits is in front.
  const tabGit = options.panel ? new StandIn() : null;
  if (tabGit) {
    tabGit.connectedRoot = true;
    tabGit.style.display = "none";
  }
  StandIn.panel = tabGit;
  StandIn.scrolled = [];
  let pendingStageCleanup = null;
  const held = new Map();
  const listeners = new Map();
  const entries = [...(options.behind ?? []), start];
  // Each entry's state, as the browser keeps it: the neutral Commits entry is told apart
  // from the Files root, which has the same address, by its state alone.
  const states = entries.map(() => null);
  states[states.length - 1] = options.startState ?? null;
  let index = entries.length - 1;
  const location = {};
  const moveTo = (url) => {
    const parsed = new URL(url, "http://127.0.0.1:8471");
    location.pathname = parsed.pathname;
    location.search = parsed.search;
    location.hash = parsed.hash;
  };
  moveTo(start);

  const history = {
    get state() {
      return states[index];
    },
    pushState(state, _title, url) {
      entries.length = index + 1;
      states.length = index + 1;
      entries.push(String(url));
      states.push(state ?? null);
      index += 1;
      moveTo(url);
    },
    replaceState(state, _title, url) {
      entries[index] = String(url);
      states[index] = state ?? null;
      moveTo(url);
    },
  };

  const commitDetail = (id) => ({
    is_repo: true,
    commit: {
      id,
      short_id: id.slice(0, 7),
      parent_ids: [],
      author: { name: "Author", email: "a@example.invalid" },
      authored_at: 1700000000,
      committed_at: 1700000000,
      subject: `commit ${id.slice(0, 7)}`,
    },
    stats: { files_changed: 0, additions: 0, deletions: 0 },
    files: [],
    files_truncated: false,
  });

  const answer = (body, status = 200) => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  });

  async function fetchRoute(url) {
    const route = String(url);
    if (route.startsWith("/api/git/repo")) {
      repositoryReads += 1;
      await held.get(route);
      if (options.gateFailures > 0) {
        options.gateFailures -= 1;
        return answer({ error: "unavailable" }, 503);
      }
      return answer(
        options.notARepository
          ? { is_repo: false }
          : { is_repo: true, head: { revision: COMMIT_B, ref: "refs/heads/main" } },
      );
    }
    if (route.startsWith("/api/git/commit/")) {
      const id = route.slice("/api/git/commit/".length);
      log.push(`GET /api/git/commit/${id}`);
      await held.get(route);
      if (options.commitRequestsFail) {
        throw new TypeError("Failed to fetch");
      }
      if (!/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(id)) {
        return answer(
          {
            error: "revision must be a full 40- or 64-character object id",
            code: "revision_not_full",
          },
          400,
        );
      }
      return id === ABSENT
        ? answer({ error: "unknown revision", code: "commit_not_found" }, 404)
        : answer(commitDetail(id));
    }
    if (route.startsWith("/api/git/log")) {
      historyReads += 1;
      await held.get("/api/git/log");
      if (options.logFails) {
        return answer({ error: "git command failed" }, 500);
      }
      return answer({
        is_repo: true,
        page: 0,
        commits: options.emptyHistory
          ? []
          : options.commits
            ? longHistory(options.commits).map((id, at, ids) => ({
                ...commitDetail(id).commit,
                parent_ids: at + 1 < ids.length ? [ids[at + 1]] : [],
              }))
            : [commitDetail(COMMIT_B).commit, commitDetail(COMMIT_A).commit],
        cursor: options.more ? "history:1" : null,
        has_more: options.more === true,
        page_cursor: "history:0",
        previous_cursor: null,
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "session",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: -1,
          head_revision: COMMIT_B,
          scope_fingerprint: "session",
        },
      });
    }
    return route.startsWith("/api/git/refs")
      ? answer({ refs: [] })
      : answer({ is_repo: true, commit_count: 2 });
  }

  const sandbox = {
    AbortController,
    console: { error: console.error, warn() {} },
    CustomEvent: class {},
    Date,
    dispatchEvent: () => true,
    document: {
      addEventListener() {},
      createElement: (tag) => new StandIn(tag),
      createElementNS: (_ns, tag) => new StandIn(tag),
      getElementById: (id) =>
        id === "tree-content" ? (options.scroller ?? null) : id === "tab-git" ? tabGit : null,
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    fetch: fetchRoute,
    history,
    HTMLElement: StandIn,
    location,
    Map,
    Math,
    METABROWSER_SETTINGS: {},
    Number,
    Promise,
    Set,
    URL,
    URLSearchParams,
    addEventListener(type, listener) {
      if (!listeners.has(type)) {
        listeners.set(type, new Set());
      }
      listeners.get(type).add(listener);
    },
    removeEventListener(type, listener) {
      listeners.get(type)?.delete(listener);
    },
    clearTimeout,
    setTimeout,
    metabrowser: {
      delegateOwnerAttribute: () => "",
      ensureAsset: async (name) => {
        assert(name === "sdk-views", "Git waits for the shared view helper bundle");
      },
      ensureKindAssets: async () => {},
      fetchPluginData: async (_plugin, route, params) => {
        comparisons.push(`${route} ${String(params.revision).slice(0, 7)}`);
        return {};
      },
      getRegisteredView: () => ({
        render: async (host) => {
          assert(host.isConnected, "Git diff renders inside connected preview staging");
          return { cancelPending() {}, dispose() {} };
        },
      }),
      icons: { copy: "" },
      // A row's ref chips' copy controls, which a row of the panel mounts; none has refs.
      mountRefMenus: () => () => {},
      // The commit page's author, the SDK's identity, whose markup this session does not
      // read (tests/dom/git-panel-behavior.js holds it).
      actorIdentityHtml: () => '<span class="actor-identity"></span>',
      // The commit page's size line, the SDK's, whose markup this session does not read
      // either (tests/dom/git-panel-behavior.js holds it).
      changeSizeLine: () => ({ parts: [], sizeParts: [], text: "", label: "", tooltip: null }),
      changeSizeLineHtml: () => '<span class="change-size-line"></span>',
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      tooltip: { hide() {}, show() {} },
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  for (const file of [
    "formatters.js",
    "navigation.js",
    "git-graph.js",
    "git-history-window.js",
    "git-panel.js",
  ]) {
    const filename = path.join(staticDir, file);
    vm.runInContext(fs.readFileSync(filename, "utf8"), sandbox, { filename });
  }
  const routes = sandbox.MetabrowserNavigationRoute;
  const previewPane = routes.createPreviewPaneLifecycle();
  let panel = null;

  /** The claim whose retained content the pane shows as busy, or null. */
  let busyClaim = null;
  const paint = (claim, text, node = new StandIn()) => {
    if (!previewPane.isCurrent(claim)) {
      return null;
    }
    preview.replaceChildren(node);
    shown.pane = text;
    return preview;
  };

  sandbox.MetabrowserShell = {
    rememberMainTabAddress() {},
    activateNavPanel(id) {
      shown.navPanel = id;
      sandbox.activeNavPanelId = id;
      if (tabGit) {
        tabGit.style.display = id === "git" ? "" : "none";
      }
      if (id === "git") {
        panel?.onShow?.();
      }
    },
    // The shell's busy state, as app.js keeps it: a claim marks content it retains as busy,
    // a later claim clears that, and only the claim that began it ends it. An empty pane,
    // or one that shows a `preview-empty` message, has nothing to retain.
    beginPreviewNavigation(claim) {
      const child = preview.children[0];
      if (!previewPane.isCurrent(claim) || !child || child.className === "preview-empty") {
        return false;
      }
      busyClaim = claim;
      return true;
    },
    claimPreview(owner, selection) {
      pendingStageCleanup?.();
      busyClaim = null;
      if (owner !== "git") {
        sandbox.MetabrowserGitPanel.cancelPending();
      }
      return previewPane.claim(owner, selection);
    },
    endPreviewNavigation(claim) {
      if (busyClaim === claim) {
        busyClaim = null;
      }
    },
    isGitHistoryLanding: () => sandbox.isGitHistoryLanding(),
    isPreviewClaimCurrent: (claim) => previewPane.isCurrent(claim),
    registerNavPanel(next) {
      panel = next;
    },
    removeNavPanel(id) {
      if (shown.navPanel === id) {
        shown.navPanel = "files";
      }
      panel = null;
    },
    renderPreviewHtml(html, claim) {
      const node = new StandIn();
      node.className = /^<div class="preview-empty"/.test(html) ? "preview-empty" : "";
      return paint(claim, html.replace(/<[^>]*>/g, ""), node);
    },
    stagePreviewNode(node, claim) {
      if (!previewPane.isCurrent(claim)) {
        return null;
      }
      pendingStageCleanup?.();
      const stage = new StandIn();
      stage.className = "preview-file-stage";
      stage.setAttribute("aria-hidden", "true");
      stage.inert = true;
      stage.appendChild(node);
      preview.appendChild(stage);
      const cleanup = () => {
        stage.remove();
        if (pendingStageCleanup === cleanup) {
          pendingStageCleanup = null;
        }
      };
      pendingStageCleanup = cleanup;
      return cleanup;
    },
    renderPreviewNode(node, claim) {
      const revision = /data-revision="([^"]*)"/.exec(node.innerHTML)?.[1];
      return paint(
        claim,
        revision
          ? `commit ${revision.slice(0, 7)}`
          : node.children.map((child) => child.textContent).join(" "),
        node,
      );
    },
    sourceFreshness: async () => null,
  };
  // What app.js calls: opening a file claims the pane, then names the file a task later.
  sandbox.__file = {
    async open(filePath) {
      const claim = sandbox.MetabrowserShell.claimPreview("file", {
        folder: false,
        path: filePath,
      });
      await new Promise((resolve) => setImmediate(resolve));
      paint(claim, `file ${filePath}`);
      previewPane.settle(claim, "content");
      return { status: "opened" };
    },
    landing() {
      shown.pane = "landing";
    },
  };
  sandbox.__previewPane = previewPane;

  const applyTarget = appSource.match(
    /\nasync function applyNavigationTarget\(target, context\) \{[\s\S]*?\n\}/,
  );
  assert(applyTarget, "applyNavigationTarget was not found in app.js");
  const landingTest = appSource.match(/\nfunction isGitHistoryLanding\(\) \{[\s\S]*?\n\}/);
  assert(landingTest, "isGitHistoryLanding was not found in app.js");
  const revealItem = appSource.match(
    /\nasync function revealAddressedItem\(route, how\) \{[\s\S]*?\n\}/,
  );
  assert(revealItem, "revealAddressedItem was not found in app.js");
  vm.runInContext(
    `
    var PULL_ROUTE_PREFIX = "/pull/";
    var PULLS_ROUTE = "/pulls";
    function isPullAddress(pathname) { return pathname.startsWith(PULL_ROUTE_PREFIX) || pathname === PULLS_ROUTE; }
    var previewPane = __previewPane;
    var navigationController = null;
    var activeNavPanelId = "files";
    var mainTabIntent = 0;
    var treeKeyboard = null;
    var mainTabs = {
      landingRoute: (source) => (source === "user" ? "open" : "history"),
      remember() {},
      // main-tabs.js's reveal, for a file's address: Files comes to the front, its pane
      // given up as a tab click's is. The tree's reveal is revealInTree's, stood in below.
      async reveal(route) {
        if (activeNavPanelId !== "files") {
          MetabrowserShell.claimPreview("none");
          MetabrowserShell.activateNavPanel("files");
        }
        if (route !== "step") {
          await revealInTree();
        }
      },
    };
    ${landingTest[0]}
    function beginViewCompositionLoad() { return null; }
    function addressedView() { return null; }
    function showPreviewTab() {}
    function deliverNavigationFragment() {}
    function showNavigationLanding() { __file.landing(); }
    function loadPullPageHost() { throw new Error("no pull-request page in this session"); }
    async function revealInTree() { return true; }
    async function revealFileRow() { return true; }
    function selectFile(path) { return __file.open(path); }
    ${revealItem[0]}
    ${applyTarget[0]}
    `,
    sandbox,
    { filename: "app.js (lifted)" },
  );
  const controller = routes.createController({ apply: sandbox.applyNavigationTarget });
  sandbox.navigationController = controller;
  routes.attachController(controller);
  await controller.start();
  let releaseGate = () => {};
  if (options.gateHeldDuringInit) {
    held.set(
      "/api/git/repo",
      new Promise((resolve) => {
        releaseGate = resolve;
      }),
    );
  }
  const initializing = sandbox.MetabrowserGitPanel.init();
  if (!options.gateHeldDuringInit) {
    await initializing;
  }

  const settle = async () => {
    for (let turn = 0; turn < 8; turn += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
    // And the timers those turns queued, as a reader's next step comes after them: the
    // panel keeps a comparison in a task after the one that delivered it.
    await new Promise((resolve) => setTimeout(resolve, 0));
  };
  await settle();

  const traverse = (delta) => {
    index += delta;
    assert(index >= 0 && index < entries.length, "history has no such entry");
    moveTo(entries[index]);
    for (const listener of [...(listeners.get("popstate") ?? [])]) {
      listener({ type: "popstate" });
    }
  };

  return {
    entries,
    held,
    history,
    repositoryReads: () => repositoryReads,
    comparisons,
    listeners,
    log,
    options,
    routes,
    settle,
    shown,
    /** Who holds the pane: every claim on it, even one that repaints the same text, moves this. */
    claim: () => previewPane.snapshot().claim,
    async back() {
      traverse(-1);
      await settle();
    },
    async forward() {
      traverse(1);
      await settle();
    },
    /** The repository gate answers at last, and `init` runs to its end. */
    async catchUp() {
      releaseGate();
      await initializing;
      await settle();
    },
    /** The reader clicking the Git tab, whose `onShow` asks the gate whether HEAD moved. */
    async showGitTab() {
      sandbox.MetabrowserShell.activateNavPanel("git");
      await settle();
    },
    /** `init` again, after a teardown. */
    async restart() {
      await sandbox.MetabrowserGitPanel.init();
      await settle();
    },
    /** An in-page open, the way the shell and plugins reach navigation. */
    async open(filePath) {
      await routes.navigation.open({ path: filePath });
      await settle();
    },
    /**
     * The reader clicking the Commits tab. main-tabs.js, which preview-pane-state-session.js
     * runs, gives up the pane, pushes the neutral entry, shows the panel, applies the
     * address, and asks the panel to land; this is that. The tab's key, `H`, does the same
     * and then asks the panel for its row, which this session, with no rows mounted, cannot
     * show; git-panel-behavior.js runs the key against the panel's rows.
     */
    async switchToCommits() {
      sandbox.MetabrowserShell.claimPreview("none");
      history.pushState({ gitLanding: true }, "", "/view/");
      sandbox.MetabrowserShell.activateNavPanel("git");
      void controller.restore();
      void sandbox.MetabrowserGitPanel.restoreCommitLanding();
      await settle();
    },
    /** The reader asking the panel to load history again after it failed. */
    async retryHistory() {
      await sandbox.MetabrowserGitPanel._internals.retryFailedPage();
      await settle();
    },
    /**
     * The Commits panel's row for *revision* (`options.panel`): whether it is mounted and
     * selected, which rows were scrolled into view since the last read, where the shared
     * scroller is, and how many pages of history were read.
     */
    row(revision) {
      const row = tabGit?.querySelector(`.git-graph-row[data-revision="${revision}"]`) ?? null;
      return {
        mounted: row !== null,
        selected: row?.classList.contains("selected") ?? false,
        scrolledIntoView: StandIn.scrolled.splice(0).map((id) => id.slice(0, 7)),
        scrollTop: options.scroller?.scrollTop ?? null,
        historyReads,
      };
    },
    /** How many entries the page has, what it asked of history, and whether focus moved. */
    facts() {
      return {
        entries: entries.length,
        historyReads,
        focusMoves: StandIn.focusMoves,
        busy: busyClaim !== null && previewPane.isCurrent(busyClaim),
        ...(options.scroller ? { scrollTop: options.scroller.scrollTop } : {}),
      };
    },
    /** The reader selecting a commit in the Git tab. */
    async selectRow(revision) {
      sandbox.MetabrowserShell.activateNavPanel("git");
      await settle();
      await sandbox.MetabrowserGitPanel._internals.selectCommit(revision);
      await settle();
    },
    read() {
      assert(!pendingStageCleanup, "settled history step releases preview staging");
      assert(
        preview.children.every((node) => node.className !== "preview-file-stage"),
        "settled history step has no hidden stage",
      );
      const requests = log.splice(0);
      return {
        url: `${location.pathname}${location.hash}`,
        pane: shown.pane,
        owner: previewPane.snapshot().owner,
        navPanel: shown.navPanel,
        requests,
      };
    },
  };
}

(async () => {
  const transcript = {};

  // A file, a commit selected over it, a file opened from there, and across them.
  {
    const page = await createPage("/view/README.md");
    const steps = {};
    steps["the page opens on a file"] = page.read();
    await page.selectRow(COMMIT_A);
    steps["selecting a commit replaces the entry"] = page.read();
    assert(page.entries.length === 1, "selecting a commit pushed an entry");
    await page.open("src/a.py");
    steps["opening a file pushes one"] = page.read();
    const beforeGitLanding = page.repositoryReads();
    await page.back();
    assert(
      page.repositoryReads() === beforeGitLanding + 1,
      "an addressed Git activation shares its repo-info read",
    );
    steps["Back shows the commit"] = page.read();
    assert(steps["Back shows the commit"].pane === `commit ${COMMIT_A.slice(0, 7)}`, "Back");
    assert(steps["Back shows the commit"].owner === "git", "Back left the pane with the file");
    await page.forward();
    steps["Forward shows the file"] = page.read();
    assert(steps["Forward shows the file"].pane === "file src/a.py", "Forward");
    assert(steps["Forward shows the file"].owner === "file", "Forward left the pane with Git");
    await page.back();
    steps["Back shows the commit again"] = page.read();
    assert(steps["Back shows the commit again"].pane === `commit ${COMMIT_A.slice(0, 7)}`, "Back");
    await page.selectRow(COMMIT_B);
    steps["another commit replaces the commit's entry"] = page.read();
    await page.forward();
    steps["Forward from it still shows the file"] = page.read();
    assert(steps["Forward from it still shows the file"].pane === "file src/a.py", "Forward");
    await page.back();
    steps["Back lands on the commit now in that entry"] = page.read();
    assert(
      steps["Back lands on the commit now in that entry"].pane === `commit ${COMMIT_B.slice(0, 7)}`,
      "Back landed on the replaced commit",
    );
    transcript["from a file, through commits"] = steps;
  }

  // A page opened on a commit's address, and a file's inner address on it.
  {
    const page = await createPage(`/commit/${COMMIT_A}/src/a.py`);
    const steps = {};
    steps["the page opens on the commit"] = page.read();
    assert(steps["the page opens on the commit"].owner === "git", "the commit did not open");
    await page.open("docs/");
    steps["opening a folder pushes an entry"] = page.read();
    await page.back();
    steps["Back shows the commit, not yet its file"] = page.read();
    assert(
      steps["Back shows the commit, not yet its file"].pane === `commit ${COMMIT_A.slice(0, 7)}`,
      "Back from a folder",
    );
    transcript["from a commit's address"] = steps;
  }

  // A step between entries of the commit shown does not load it again.
  {
    const page = await createPage(`/commit/${COMMIT_A}`);
    page.read();
    page.history.pushState(null, "", `/commit/${COMMIT_A}#diff-1`);
    const claim = page.claim();
    await page.back();
    const fragment = page.read();
    assert(fragment.requests.length === 0, "a fragment step asked for the commit again");
    // The detail is cached, so only the claim tells a step that changes nothing from one that
    // selects the commit again, which renders the diff anew and resets the pane.
    assert(page.claim() === claim, "a fragment step selected the commit again");
    assert(fragment.pane === `commit ${COMMIT_A.slice(0, 7)}`, "a fragment step lost the commit");
    transcript["a fragment on the commit shown"] = fragment;
  }

  // Stepping on before the commit has answered, while the panel catches up and while the
  // commit itself loads: the later entry keeps the pane and nothing paints over it.
  for (const [step, held] of [
    ["while the panel catches up", "/api/git/repo"],
    ["while the commit loads", `/api/git/commit/${COMMIT_A}`],
  ]) {
    const page = await createPage("/view/README.md");
    await page.selectRow(COMMIT_B);
    page.history.replaceState(null, "", `/commit/${COMMIT_A}`);
    await page.open("src/a.py");
    page.read();
    let release = () => {};
    page.held.set(held, new Promise((resolve) => (release = resolve)));
    await page.back();
    await page.forward();
    release();
    await page.settle();
    const after = page.read();
    assert(after.pane === "file src/a.py", `${step}: a stale commit took the pane`);
    assert(after.owner === "file", `${step}: Git kept the pane`);
    transcript[`stepping on ${step}`] = after;
  }

  // Back onto a commit the repository lacks, and a short ID, say which they are.
  {
    const page = await createPage(`/commit/${ABSENT}`);
    const absent = page.read();
    assert(
      absent.pane.startsWith("This commit was not found."),
      `an absent commit: ${absent.pane}`,
    );
    const short = await createPage(`/commit/${SHORT}`);
    const opened = short.read();
    assert(
      opened.pane.startsWith("This address needs the full commit ID."),
      `a short ID: ${opened.pane}`,
    );
    // The remedy, not the ID: the address bar already shows what was typed
    // (docs/design-system-messages.md).
    assert(opened.pane.includes("full lowercase ID"), "a short ID's state does not say what to do");
    await short.open("src/a.py");
    short.read();
    await short.back();
    const landed = short.read();
    assert(landed.pane === opened.pane, `Back onto a short ID: ${landed.pane}`);
    // Whether an ID is full is a fact about its text, which a request lost on the way to being
    // refused again does not change: the address still cannot work, and the sentence says why.
    short.options.commitRequestsFail = true;
    await short.open("src/a.py");
    short.read();
    await short.back();
    const unreachable = short.read();
    assert(unreachable.pane === opened.pane, `a short ID, unreachable: ${unreachable.pane}`);
    short.options.commitRequestsFail = false;
    // The route's grammar admits capitals and its full-ID rule does not, so an ID of the right
    // length is refused too, and the sentence has to say why.
    const upper = await createPage(`/commit/${COMMIT_A.toUpperCase()}`);
    const uppercase = upper.read();
    assert(
      uppercase.pane.startsWith("This address needs the full commit ID."),
      `capitals: ${uppercase.pane}`,
    );
    assert(uppercase.pane.includes("lowercase"), `capitals, not said: ${uppercase.pane}`);
    transcript["an address the repository cannot answer"] = {
      absent,
      opened,
      landed,
      unreachable,
      uppercase,
    };
  }

  // Stepping before the panel is ready. The panel adds its listener only when the repository
  // gate answers, so what it restores is where the reader is by then, not where the page opened.
  {
    const page = await createPage("/view/src/a.py", {
      behind: [`/commit/${COMMIT_A}`],
      gateHeldDuringInit: true,
    });
    page.read();
    await page.back();
    const waiting = page.read();
    await page.catchUp();
    const ready = page.read();
    assert(ready.pane === `commit ${COMMIT_A.slice(0, 7)}`, `an early Back: ${ready.pane}`);
    assert(ready.owner === "git", "an early Back left the pane with the file");
    assert(ready.navPanel === "git", "an early Back did not show the Git panel");

    const opened = await createPage(`/commit/${COMMIT_A}`, { gateHeldDuringInit: true });
    await opened.open("src/a.py");
    await opened.catchUp();
    const moved = opened.read();
    assert(moved.pane === "file src/a.py", `the address the page opened on: ${moved.pane}`);
    assert(moved.owner === "file", "the address the page opened on took the pane");
    transcript["stepping before the panel is ready"] = { waiting, ready, moved };
  }

  // A landing the panel does not outlive paints nothing: there is no panel behind the commit,
  // and nothing would handle the next one. Only an answer that the root is no longer a
  // repository tears the panel down.
  {
    const step = "the root stopped being a repository";
    const page = await createPage("/view/README.md");
    await page.selectRow(COMMIT_A);
    await page.open("src/a.py");
    page.read();
    page.options.notARepository = true;
    await page.back();
    const after = page.read();
    assert(after.pane === "file src/a.py", `${step}: ${after.pane}`);
    assert(after.owner === "file", `${step}: a commit took the pane with no panel behind it`);
    assert(after.navPanel === "files", `${step}: ${after.navPanel}`);
    assert(page.listeners.get("popstate")?.size === 1, `${step}: the panel still listens`);
    transcript[`a landing when ${step}`] = after;
  }

  // A gate that gets no answer (a 503, a refused or timed-out connection) is not an answer
  // that the root stopped being a repository: the panel and its rows stay, and the landing
  // shows its commit. Tearing down here removed Commits from the page for good (mb-5gs6).
  {
    const step = "the repository gate failed once";
    const page = await createPage("/view/README.md");
    await page.selectRow(COMMIT_A);
    await page.open("src/a.py");
    page.read();
    page.options.gateFailures = 1;
    await page.back();
    const after = page.read();
    assert(after.pane === `commit ${COMMIT_A.slice(0, 7)}`, `${step}: ${after.pane}`);
    assert(after.owner === "git", `${step}: the commit did not take the pane`);
    assert(after.navPanel === "git", `${step}: ${after.navPanel}`);
    // The navigation controller's listener and the panel's own: the panel did not leave.
    assert(page.listeners.get("popstate")?.size === 2, `${step}: the panel stopped listening`);
    transcript[`a landing when ${step}`] = after;
  }

  // A panel that went away and came back starts over: neither a selection nor a refusal from
  // its previous life answers for the pane now.
  {
    const page = await createPage(`/commit/${COMMIT_A}`);
    page.options.notARepository = true;
    await page.showGitTab();
    page.options.notARepository = false;
    page.read();
    await page.restart();
    const selection = page.read();
    assert(selection.navPanel === "git", "an old selection stood in for the one restored");
    assert(selection.requests.length === 1, "the restart did not load the commit it restored");
    assert(selection.pane === `commit ${COMMIT_A.slice(0, 7)}`, `restart: ${selection.pane}`);

    const short = await createPage(`/commit/${SHORT}`);
    short.options.notARepository = true;
    await short.showGitTab();
    short.options.notARepository = false;
    short.options.commitRequestsFail = true;
    short.read();
    await short.restart();
    const refusal = short.read();
    assert(
      refusal.pane === "Could not load this commit.",
      `an old refusal stood in for this failure: ${refusal.pane}`,
    );
    transcript["a panel that came back starts over"] = { selection, refusal };
  }

  // A folder that is not a repository has no panel, and nothing listens for a landing.
  {
    const page = await createPage("/view/README.md", { notARepository: true });
    await page.open("src/a.py");
    await page.back();
    const shown = page.read();
    assert(shown.pane === "file README.md", `a plain folder's Back: ${shown.pane}`);
    assert(shown.navPanel === "files", "a plain folder's Back moved the nav panel");
    assert(page.listeners.get("popstate")?.size === 1, "a plain folder holds a second listener");
    transcript["a folder that is not a repository"] = shown;
  }

  // A commit opened again shows its diff from the comparison kept for its commit ID, by a
  // row and by Back alike: each commit's comparison is asked for once.
  {
    const page = await createPage("/view/README.md");
    await page.selectRow(COMMIT_A);
    await page.selectRow(COMMIT_B);
    await page.selectRow(COMMIT_A);
    const reselected = page.read();
    await page.open("src/a.py");
    page.read();
    await page.back();
    const back = page.read();
    assert(back.pane === `commit ${COMMIT_A.slice(0, 7)}`, `Back onto the commit: ${back.pane}`);
    const asked = [...page.comparisons];
    assert(asked.length === 2, `each comparison is asked for once: ${JSON.stringify(asked)}`);
    transcript["a commit opened again"] = { reselected, back, comparisons: asked };
  }

  // Switching to Commits names no commit and lands on the newest one, the top row. The pane
  // keeps what it showed while the first page of history is on its way, and the newest
  // commit's address replaces the tab's neutral entry. A return after an older commit lands
  // on the newest again, and an entry that names a commit still shows that commit.
  {
    const scroller = new StandIn();
    scroller.scrollTop = 0;
    scroller.clientHeight = 440;
    const page = await createPage("/view/README.md", { scroller });
    const steps = {};
    steps["the page opens on a file"] = page.read();
    let release = () => {};
    page.held.set("/api/git/log", new Promise((resolve) => (release = resolve)));
    await page.switchToCommits();
    const waiting = { ...page.read(), ...page.facts() };
    steps["Commits, while the first page of history loads"] = waiting;
    assert(waiting.url === "/view/", `the switch's entry: ${waiting.url}`);
    assert(waiting.pane === "file README.md", `the switch painted over the pane: ${waiting.pane}`);
    assert(waiting.owner === "git", "the landing did not take the pane");
    assert(waiting.requests.length === 0, "a commit was asked for before history named one");
    // The first refresh replaces the walk, and the landing's busy state outlives it.
    assert(waiting.busy, "the retained pane is not busy while history loads");
    page.held.delete("/api/git/log");
    release();
    await page.settle();
    const landed = { ...page.read(), ...page.facts() };
    steps["the newest commit, once history arrives"] = landed;
    assert(landed.url === `/commit/${COMMIT_B}`, `the first visit landed on ${landed.url}`);
    assert(landed.pane === `commit ${COMMIT_B.slice(0, 7)}`, `the first visit: ${landed.pane}`);
    assert(
      landed.entries === 2,
      "the newest commit pushed an entry instead of replacing the tab's",
    );
    assert(page.history.state === null, "the newest commit's entry is still the neutral one");
    assert(landed.historyReads === 1, "the landing asked for history more than once");
    assert(!landed.busy, "the pane is still busy after the newest commit is shown");

    await page.selectRow(COMMIT_A);
    steps["an older commit"] = page.read();
    await page.open("src/a.py");
    steps["a file"] = page.read();
    scroller.scrollTop = 900;
    await page.switchToCommits();
    const again = { ...page.read(), ...page.facts() };
    steps["Commits again"] = again;
    assert(again.url === `/commit/${COMMIT_B}`, `a return landed on ${again.url}`);
    assert(again.requests.length === 0, "the newest commit's detail was asked for again");
    assert(again.historyReads === 1, "a return asked for history again");
    assert(again.scrollTop === 0, "the newest row was left out of view");
    assert(again.focusMoves === 0, "a click's landing moved focus");

    await page.back();
    steps.Back = page.read();
    assert(steps.Back.url === "/view/src/a.py", `Back from Commits: ${steps.Back.url}`);
    await page.back();
    steps["Back onto the older commit's entry"] = page.read();
    assert(
      steps["Back onto the older commit's entry"].pane === `commit ${COMMIT_A.slice(0, 7)}`,
      "an entry that names a commit lost to the newest",
    );
    transcript["switching to Commits"] = steps;
  }

  // The reader left the tab's entry before history arrived: the late page takes nothing, and
  // Back onto the entry lands on the newest commit then.
  {
    const page = await createPage("/view/README.md");
    let release = () => {};
    page.held.set("/api/git/log", new Promise((resolve) => (release = resolve)));
    await page.switchToCommits();
    assert(page.facts().busy, "the retained pane is not busy while history loads");
    await page.open("src/a.py");
    // The file's claim cancels the landing, and with it the busy state.
    assert(!page.facts().busy, "the pane stayed busy after the reader moved on");
    page.held.delete("/api/git/log");
    release();
    await page.settle();
    const movedOn = page.read();
    assert(movedOn.pane === "file src/a.py", `a late first page took the pane: ${movedOn.pane}`);
    assert(!page.facts().busy, "a late first page made the file busy");
    assert(movedOn.requests.length === 0, "a late first page asked for a commit");
    await page.back();
    const back = { ...page.read(), ...page.facts() };
    assert(back.url === `/commit/${COMMIT_B}`, `Back onto the tab's entry: ${back.url}`);
    assert(back.entries === 3, "Back onto the tab's entry pushed another");
    transcript["an entry left before history arrived"] = { movedOn, back };
  }

  // A reload onto the tab's entry lands on the newest commit once the panel is ready.
  {
    const page = await createPage("/view/", { startState: { gitLanding: true } });
    const reloaded = page.read();
    assert(reloaded.url === `/commit/${COMMIT_B}`, `a reload onto the entry: ${reloaded.url}`);
    transcript["a reload onto the tab's entry"] = reloaded;
  }

  // A commit's address reveals its row once the history read holds it (git-panel.js,
  // revealWaitingCommit): the first page holds 250 commits, newest first, and more follow.
  // A commit in that page has its row mounted, selected, and scrolled to. A commit past the
  // pages read has no row, and no page is read for it. A reader who moves on before the
  // first page arrives, to another commit or to a file, is not scrolled back to it: Files
  // shares the scroller.
  {
    const deep = longHistory(250)[200];
    const outside = "d".repeat(40);
    const newScroller = () => {
      const scroller = new StandIn();
      scroller.scrollTop = 0;
      scroller.clientHeight = 440;
      return scroller;
    };
    const steps = {};
    const options = () => ({ scroller: newScroller(), panel: true, commits: 250, more: true });

    const inPage = await createPage(`/commit/${deep}`, options());
    const revealed = { ...inPage.read(), ...inPage.row(deep) };
    steps["a commit in the first page: its row is mounted, selected, and scrolled to"] = revealed;
    assert(revealed.mounted && revealed.selected, "the commit's row is not mounted and selected");
    assert(revealed.scrollTop > 0, "the scroller did not move to the commit's row");
    assert(revealed.scrolledIntoView.includes(deep.slice(0, 7)), "the row was not scrolled to");
    assert(revealed.historyReads === 1, "a commit in the first page read another page");
    assert(inPage.facts().focusMoves === 0, "a reveal moved focus");

    const past = await createPage(`/commit/${outside}`, options());
    const unread = { ...past.read(), ...past.row(outside) };
    steps["a commit past the pages read: shown, with no row, and no page read for it"] = unread;
    assert(unread.pane === `commit ${outside.slice(0, 7)}`, `past the pages: ${unread.pane}`);
    assert(!unread.mounted, "a commit past the pages read has a row");
    assert(unread.scrollTop === 0, "the scroller moved for a commit past the pages read");
    assert(unread.historyReads === 1, "the history was paged for a commit past the pages read");

    // The landing selects the commit while the first page is on its way.
    const moving = await createPage("/view/README.md", {
      ...options(),
      behind: [`/commit/${deep}`],
    });
    let releaseMoving = () => {};
    moving.held.set("/api/git/log", new Promise((resolve) => (releaseMoving = resolve)));
    await moving.back();
    const waiting = { ...moving.read(), ...moving.row(deep) };
    steps["Back to a commit's address while the first page loads"] = waiting;
    await moving.selectRow(COMMIT_B);
    moving.options.scroller.scrollTop = 0;
    moving.held.delete("/api/git/log");
    releaseMoving();
    await moving.settle();
    const movedOn = { ...moving.read(), ...moving.row(deep) };
    steps["another commit selected before the page arrives: no scroll to the first"] = movedOn;
    assert(movedOn.scrollTop === 0, "the page that arrived scrolled to a commit left behind");
    assert(
      !movedOn.scrolledIntoView.includes(deep.slice(0, 7)),
      "the page that arrived revealed a commit left behind",
    );

    const leaving = await createPage("/view/README.md", {
      ...options(),
      behind: [`/commit/${deep}`],
    });
    let releaseLeaving = () => {};
    leaving.held.set("/api/git/log", new Promise((resolve) => (releaseLeaving = resolve)));
    await leaving.back();
    steps["Back to it again, while the first page loads"] = {
      ...leaving.read(),
      ...leaving.row(deep),
    };
    await leaving.forward();
    // Files' tree, scrolled where the reader left it, in the scroller Commits shares.
    leaving.options.scroller.scrollTop = 123;
    leaving.held.delete("/api/git/log");
    releaseLeaving();
    await leaving.settle();
    const left = { ...leaving.read(), ...leaving.row(deep) };
    steps["Forward to a file before the page arrives: the Files tree is not scrolled"] = left;
    assert(left.navPanel === "files", `the file left ${left.navPanel} in front`);
    assert(
      left.scrollTop === 123,
      `the page that arrived scrolled the Files tree: ${left.scrollTop}`,
    );
    assert(
      !left.scrolledIntoView.includes(deep.slice(0, 7)),
      "the page that arrived revealed the commit under the Files tree",
    );
    StandIn.panel = null;
    transcript["a commit's address reveals its row"] = steps;
  }

  // An empty history selects nothing and says so; history that failed says so, and the retry
  // that loads it lands on the newest commit.
  {
    const empty = await createPage("/view/README.md", { emptyHistory: true });
    await empty.switchToCommits();
    const emptyRead = empty.read();
    assert(emptyRead.url === "/view/", "an empty history replaced the tab's entry");
    assert(emptyRead.pane === "No commits yet.", `an empty history: ${emptyRead.pane}`);
    assert(emptyRead.requests.length === 0, "an empty history asked for a commit");

    const failing = await createPage("/view/README.md", { logFails: true });
    let releaseFailure = () => {};
    failing.held.set("/api/git/log", new Promise((resolve) => (releaseFailure = resolve)));
    await failing.switchToCommits();
    const failingBusy = failing.facts().busy;
    assert(failingBusy, "the retained pane is not busy while the failing history loads");
    failing.held.delete("/api/git/log");
    releaseFailure();
    await failing.settle();
    const failed = { ...failing.read(), busy: failing.facts().busy };
    assert(failed.pane === "Could not load the commit history.", `failed: ${failed.pane}`);
    assert(!failed.busy, "the pane stayed busy after the failure was shown");
    failing.options.logFails = false;
    await failing.retryHistory();
    const retried = failing.read();
    assert(retried.url === `/commit/${COMMIT_B}`, `the retry landed on ${retried.url}`);
    transcript["an empty or failed history"] = { empty: emptyRead, failed, retried };
  }

  process.stdout.write(`${JSON.stringify(transcript, null, 2)}\n`);
})().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exit(1);
});
