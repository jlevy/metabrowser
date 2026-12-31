// Behavioral checks for the Git nav panel.
//
// The panel is exercised through a fake DOM and a stubbed `fetch`, so
// these assertions cover the parts that are easy to get wrong and
// invisible in a screenshot: which rows are navigable, what the hover
// card says, whether a truncated file list admits it, and whether a
// stale in-flight request can overwrite a newer selection, and whether
// the first commit opened in a fresh shell loads the diff plugin before
// asking it to render.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const failures = [];

function assertEqual(label, actual, expected) {
  const a = JSON.stringify(actual);
  const b = JSON.stringify(expected);
  if (a !== b) {
    failures.push(`${label}: expected ${b} got ${a}`);
  }
}

function assertTrue(label, value) {
  if (!value) {
    failures.push(`${label}: expected true`);
  }
}

function assertContains(label, haystack, needle) {
  if (!String(haystack).includes(needle)) {
    failures.push(`${label}: expected to contain ${JSON.stringify(needle)}`);
  }
}

function assertNotContains(label, haystack, needle) {
  if (String(haystack).includes(needle)) {
    failures.push(`${label}: expected NOT to contain ${JSON.stringify(needle)}`);
  }
}

// A hover card's change line, as a reader sees it: its markup's text, without the words a
// screen reader is told in its place.
/** The hover card's size line as it reads, "32 files changed · 56.9 KB compressed (…)". */
function sizeLineText(html) {
  const line = String(html).match(/<div class="git-commit-size-line">(.*?)<\/div>/s);
  return line === null
    ? null
    : line[1]
        .replace(/<span class="visually-hidden">[^<]*<\/span>/g, "")
        .replace(/<[^>]*>/g, "")
        .replaceAll("\u00a0", " ");
}

function changeLineText(html) {
  const line = String(html).match(
    /<span class="git-commit-change-line" aria-hidden="true">(.*?)<\/div>/s,
  );
  return line === null ? null : line[1].replace(/<[^>]*>/g, "");
}

// ── Fake DOM ─────────────────────────────────────────────────

class FakeClassList {
  constructor(element) {
    this.element = element;
  }
  add(...names) {
    for (const name of names) {
      this.element.classNames.add(name);
    }
  }
  remove(...names) {
    for (const name of names) {
      this.element.classNames.delete(name);
    }
  }
  contains(name) {
    return this.element.classNames.has(name);
  }
  toggle(name, force) {
    const enabled = force === undefined ? !this.contains(name) : Boolean(force);
    if (enabled) {
      this.add(name);
    } else {
      this.remove(name);
    }
    return enabled;
  }
}

class FakeElement {
  constructor(tagName, document) {
    this.tagName = String(tagName).toUpperCase();
    this.ownerDocument = document;
    this.parentNode = null;
    this.children = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.classNames = new Set();
    this.classList = new FakeClassList(this);
    this.dataset = {};
    // `style` is a bag with the one CSSOM method the panel uses: custom
    // properties are how the row pitch reaches the skeleton CSS without
    // restating SWIMLANE_HEIGHT there.
    this.style = {
      setProperty(name, value) {
        this[name] = value;
      },
      getPropertyValue(name) {
        return this[name] ?? "";
      },
    };
    this._text = "";
    this._html = "";
    this._hovered = false;
    this.scrollCalls = [];
    // The options of each focus() call, so a test can tell focus that scrolls from focus
    // that does not.
    this.focusCalls = [];
    // Layout the panel actually reads. The Git panel converts between the
    // scroller's coordinate space and the virtualized list's by summing
    // the heights of the chrome above the list, so a fake DOM reporting
    // nothing here cannot exercise that conversion.
    this.offsetHeight = 0;
  }

  set className(value) {
    this.classNames = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get className() {
    return Array.from(this.classNames).join(" ");
  }
  get parentElement() {
    return this.parentNode;
  }
  get isConnected() {
    return this === this.ownerDocument.root || Boolean(this.parentNode?.isConnected);
  }
  get firstElementChild() {
    return this.children[0] || null;
  }
  get childNodes() {
    return this.children;
  }
  get firstChild() {
    return this.children[0] ?? null;
  }
  get lastChild() {
    return this.children.at(-1) ?? null;
  }

  set textContent(value) {
    this._text = String(value);
    this.children = [];
  }
  get textContent() {
    if (this._text) {
      return this._text;
    }
    return this.children.map((child) => child.textContent).join("");
  }

  set innerHTML(value) {
    this._html = String(value);
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    if (this._html.startsWith('<div class="loading ')) {
      const loading = new FakeElement("div", this.ownerDocument);
      loading.className = "loading mb-delayed-loading";
      this.appendChild(loading);
    }
    // The place the commit's Diff summary is drawn in, at the summary's top (mb-pb35).
    if (
      this._html.includes(
        '<div class="git-commit-diff-summary metabrowser-diff-host page-header-line">',
      )
    ) {
      const summaryHost = new FakeElement("div", this.ownerDocument);
      summaryHost.className = "git-commit-diff-summary metabrowser-diff-host page-header-line";
      this.appendChild(summaryHost);
    }
    if (this._html.includes("git-commit-diff")) {
      const diffHost = new FakeElement("div", this.ownerDocument);
      diffHost.className = "git-commit-diff";
      this.appendChild(diffHost);
    }
    if (this._html.includes('<div class="git-commit-byline ')) {
      const byline = new FakeElement("div", this.ownerDocument);
      byline.className = "git-commit-byline page-header-line";
      const identitySpan = new FakeElement("span", this.ownerDocument);
      identitySpan.className = "actor-identity";
      const authorEl = new FakeElement("strong", this.ownerDocument);
      authorEl.className = "actor-name git-commit-author";
      const authorMatch = this._html.match(
        /<strong class="actor-name git-commit-author">([^<]*)<\/strong>/,
      );
      authorEl.textContent = authorMatch ? authorMatch[1] : "";
      identitySpan.appendChild(authorEl);
      byline.appendChild(identitySpan);
      this.appendChild(byline);
    }
    // The full summary's identity group and its refs, so a test can watch the refs of a
    // summary on screen replaced in place.
    if (this._html.includes('<span class="git-commit-identity">')) {
      const identity = new FakeElement("span", this.ownerDocument);
      identity.className = "git-commit-identity";
      const refs = this._html.match(
        /<span class="git-commit-refs">([\s\S]*?)<\/span><\/span><\/div><div class="git-commit-ages /,
      );
      if (refs) {
        const group = new FakeElement("span", this.ownerDocument);
        group.className = "git-commit-refs";
        group.innerHTML = refs[1];
        identity.appendChild(group);
      }
      this.appendChild(identity);
    }
    for (const match of this._html.matchAll(
      /class="[^"]*git-commit-file[^"]*"[^>]*data-path="([^"]+)"/g,
    )) {
      const row = new FakeElement("button", this.ownerDocument);
      row.className = "git-commit-file";
      row.dataset.path = match[1];
      this.appendChild(row);
    }
  }
  get innerHTML() {
    if (this._html) {
      return this._html;
    }
    return this.children.map((child) => child.outerHTML).join("");
  }

  get outerHTML() {
    const attrs = Array.from(this.attributes.entries())
      .map(([name, value]) => ` ${name}="${value}"`)
      .join("");
    const cls = this.classNames.size ? ` class="${this.className}"` : "";
    return `<${this.tagName.toLowerCase()}${cls}${attrs}>${this.innerHTML}${this._text}</${this.tagName.toLowerCase()}>`;
  }

  // A real element reflects its class attribute in its className, as the age builder
  // reads and writes it.
  setAttribute(name, value) {
    if (name === "class") {
      this.className = value;
      return;
    }
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    if (name === "class") {
      return this.classNames.size ? this.className : null;
    }
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  appendChild(child) {
    if (child.isFragment) {
      // A real fragment empties into its new parent.
      for (const node of child.children.splice(0)) {
        node.parentNode = this;
        this.children.push(node);
      }
      return child;
    }
    child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  insertBefore(child, before) {
    child.remove();
    child.parentNode = this;
    const index = before === null ? this.children.length : this.children.indexOf(before);
    this.children.splice(index, 0, child);
    return child;
  }
  /** Text appended as a string, as `Element.append` takes it, is a text node of its own. */
  append(...nodes) {
    for (const node of nodes) {
      if (typeof node === "string") {
        const text = new FakeElement("#text", this.ownerDocument);
        text.textContent = node;
        this.appendChild(text);
      } else {
        this.appendChild(node);
      }
    }
  }
  prepend(...nodes) {
    const first = this.children[0] ?? null;
    for (const node of nodes) {
      if (typeof node === "string") {
        const text = new FakeElement("#text", this.ownerDocument);
        text.textContent = node;
        this.insertBefore(text, first);
      } else {
        this.insertBefore(node, first);
      }
    }
  }
  replaceWith(...nodes) {
    const parent = this.parentNode;
    if (!parent) {
      return;
    }
    for (const node of nodes) {
      if (typeof node === "string") {
        const text = new FakeElement("#text", this.ownerDocument);
        text.textContent = node;
        parent.insertBefore(text, this);
      } else {
        parent.insertBefore(node, this);
      }
    }
    this.remove();
  }
  replaceChildren(...nodes) {
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    this._html = "";
    this._text = "";
    this.append(...nodes);
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
      this.parentNode = null;
    }
  }
  addEventListener(type, handler) {
    if (!this.listeners.has(type)) {
      this.listeners.set(type, []);
    }
    this.listeners.get(type).push(handler);
  }
  removeEventListener(type, handler) {
    const listeners = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      listeners.filter((candidate) => candidate !== handler),
    );
  }
  dispatch(type, event = {}) {
    for (const handler of this.listeners.get(type) ?? []) {
      handler(event);
    }
  }
  focus(options) {
    this.focusCalls.push(options ?? null);
    const previous = this.ownerDocument.activeElement;
    if (previous === this) {
      return;
    }
    previous?.dispatch("blur", { target: previous, relatedTarget: this });
    this.ownerDocument.activeElement = this;
    this.dispatch("focus", { target: this, relatedTarget: previous });
    for (let current = this; current; current = current.parentNode) {
      current.dispatch("focusin", { target: this, relatedTarget: previous });
    }
  }
  scrollIntoView(options) {
    this.scrollCalls.push(options);
  }
  matches(selector) {
    if (selector === ":hover") {
      return this._hovered;
    }
    return false;
  }
  descendants() {
    const out = [];
    for (const child of this.children) {
      out.push(child, ...child.descendants());
    }
    return out;
  }
  querySelectorAll(selector) {
    return this.descendants().filter((node) => node.matchesSelector(selector));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  matchesSelector(selector) {
    // Only the selector forms the panel actually uses.
    if (selector.includes(" > ")) {
      const parts = selector.split(" > ").map((part) => part.trim());
      if (!this.matchesSelector(parts.at(-1))) {
        return false;
      }
      return Boolean(this.parentNode?.matchesSelector(parts.slice(0, -1).join(" > ")));
    }
    let rest = selector.trim();
    const tagMatch = rest.match(/^([a-z][a-z0-9-]*)/i);
    if (tagMatch) {
      if (this.tagName !== tagMatch[1].toUpperCase()) {
        return false;
      }
      rest = rest.slice(tagMatch[0].length);
    }
    let matchedAny = Boolean(tagMatch);
    while (rest.startsWith(".")) {
      const classMatch = rest.match(/^\.([a-z0-9-]+)/i);
      if (!classMatch) {
        break;
      }
      if (!this.classNames.has(classMatch[1])) {
        return false;
      }
      matchedAny = true;
      rest = rest.slice(classMatch[0].length);
    }
    const attrMatch = rest.match(/\[data-([a-z-]+)(?:="([^"]*)")?\]/);
    if (attrMatch) {
      const key = attrMatch[1].replace(/-([a-z])/g, (_m, c) => c.toUpperCase());
      if (this.dataset[key] === undefined) {
        return false;
      }
      if (attrMatch[2] !== undefined && this.dataset[key] !== attrMatch[2]) {
        return false;
      }
      matchedAny = true;
    }
    return matchedAny;
  }
}

class FakeSvgElement extends FakeElement {
  constructor(tagName, document) {
    super(tagName, document);
    this.tagName = tagName;
  }
}

class FakeDocument {
  constructor() {
    this.byId = new Map();
    this.root = new FakeElement("body", this);
    this.activeElement = null;
  }
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }
  createElementNS(_ns, tagName) {
    return new FakeSvgElement(tagName, this);
  }
  createDocumentFragment() {
    // A fragment behaves like a container whose children move to the
    // parent it is appended to, which is the only property the panel
    // relies on (one insertion per page rather than per row).
    const fragment = new FakeElement("#document-fragment", this);
    fragment.isFragment = true;
    return fragment;
  }
  register(id, element) {
    element.dataset.id = id;
    this.byId.set(id, element);
    this.root.appendChild(element);
    return element;
  }
  getElementById(id) {
    return this.byId.get(id) ?? null;
  }
  querySelectorAll(selector) {
    return this.root.querySelectorAll(selector);
  }
  querySelector(selector) {
    return this.root.querySelector(selector);
  }
  addEventListener() {}
  removeEventListener() {}
}

// ── Sandbox ──────────────────────────────────────────────────

const document = new FakeDocument();
const sandbox = {};
sandbox.window = sandbox;
// The address app.js's lifted startPreviewAtTop reads as each install commits.
sandbox.location = { pathname: "/commits" };
sandbox.globalThis = sandbox;
sandbox.document = document;
sandbox.console = console;
sandbox.setTimeout = setTimeout;
sandbox.clearTimeout = clearTimeout;
sandbox.AbortController = AbortController;
sandbox.Date = Date;
sandbox.Number = Number;
sandbox.Math = Math;
sandbox.URLSearchParams = URLSearchParams;
sandbox.CustomEvent = class CustomEvent {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};
sandbox.HTMLElement = FakeElement;
sandbox.METABROWSER_SETTINGS = {
  GIT_LOG_LIMIT: 2,
  GIT_HISTORY_WINDOW_MAX_ROWS: 3,
  GIT_HISTORY_WINDOW_OVERSCAN_ROWS: 1,
  GIT_HISTORY_PAGE_CACHE_PAGES: 2,
  GIT_HISTORY_SEGMENT_REBASE_PX: 220,
  GIT_HOVER_DEBOUNCE_MS: 5,
  GIT_DETAIL_CACHE_SIZE: 3,
  // Four answers of about 930 bytes fit and a fifth evicts; one over 1,000 bytes is not kept.
  GIT_COMPARISON_CACHE_BYTES: 4000,
};

const openedPaths = [];
sandbox.dispatchEvent = () => {};
sandbox.addEventListener = () => {};
sandbox.removeEventListener = () => {};
// Navigation goes through the documented namespace. The panel used to dispatch
// `metabrowser:open-path`, which the SDK 0.2 break removed with no shim.
sandbox.MetabrowserNavigationRoute = {
  navigation: {
    open: (target) => {
      openedPaths.push(target.path);
      return Promise.resolve({ status: "opened" });
    },
  },
  // The comparison address space: a selected commit owns the URL.
  commitHref: (revision, file = "") =>
    `/commit/${encodeURIComponent(revision)}${file ? `/${file}` : ""}`,
  parseCommit: () => null,
};
/** @type {string[]} Routes the panel replaced, newest last. */
const replacedRoutes = [];
// Whether the address is the neutral Commits entry, which a switch to Commits pushes. A
// replaced entry is a commit's address, so it is the neutral entry no longer.
let neutralLanding = false;
sandbox.history = {
  replaceState: (_state, _title, url) => {
    replacedRoutes.push(String(url));
    neutralLanding = false;
  },
};

// Shell bridge stub. Pending state is shell-owned so file and Git navigation
// exercise the same claim-scoped lifecycle.
let previewHtml = "";
let previewNode = null;
let previewClaim = 0;
let pendingStageCleanup = null;
const stagedPreviewNodes = [];
document.register("preview-pane", document.createElement("div"));
// The page's freshness controller: null when a folder is served.
let freshnessController = null;
const removedPanels = [];
let registeredPanel = null;
sandbox.MetabrowserShell = {
  rememberMainTabAddress() {},
  isGitHistoryLanding: () => neutralLanding,
  claimPreview: () => {
    pendingStageCleanup?.();
    previewClaim += 1;
    return previewClaim;
  },
  isPreviewClaimCurrent: (claim) => claim === previewClaim,
  beginPreviewNavigation: (claim) => {
    if (claim !== previewClaim) {
      return false;
    }
    const preview = document.getElementById("preview-pane");
    if (
      !preview?.firstElementChild ||
      preview.firstElementChild.classList.contains("preview-empty")
    ) {
      return false;
    }
    preview.classList.add("preview-navigation-pending");
    preview.setAttribute("aria-busy", "true");
    preview.setAttribute("data-preview-pending-claim", String(claim));
    return true;
  },
  endPreviewNavigation: (claim) => {
    const preview = document.getElementById("preview-pane");
    if (preview?.getAttribute("data-preview-pending-claim") !== String(claim)) {
      return;
    }
    preview.classList.remove("preview-navigation-pending");
    preview.removeAttribute("aria-busy");
    preview.removeAttribute("data-preview-pending-claim");
  },
  registerNavPanel: (panel) => {
    registeredPanel = panel;
  },
  removeNavPanel: (id) => removedPanels.push(id),
  renderPreviewHtml: (html, claim) => {
    if (claim !== undefined && claim !== previewClaim) {
      return null;
    }
    previewHtml = html;
    const preview = document.getElementById("preview-pane");
    preview.innerHTML = html;
    return preview;
  },
  stagePreviewNode: (node, claim) => {
    if (claim !== previewClaim) {
      return null;
    }
    pendingStageCleanup?.();
    const stage = document.createElement("div");
    stage.className = "preview-file-stage";
    stage.appendChild(node);
    document.getElementById("preview-pane").appendChild(stage);
    stagedPreviewNodes.push(node);
    const cleanup = () => {
      stage.remove();
      if (pendingStageCleanup === cleanup) {
        pendingStageCleanup = null;
      }
    };
    pendingStageCleanup = cleanup;
    return cleanup;
  },
  renderPreviewNode: (node, claim) => {
    if (claim !== undefined && claim !== previewClaim) {
      return null;
    }
    previewHtml = node.innerHTML;
    previewNode = node;
    document.getElementById("preview-pane").replaceChildren(node);
    return node;
  },
  activateNavPanel: () => {},
  sourceFreshness: async () => freshnessController,
};

// A fresh directory shell has configured plugin descriptors but has not
// evaluated the diff plugin yet. The view appears only after its kind
// assets load, matching the on-demand browser lifecycle.
let diffAssetsLoaded = false;
const ensuredKinds = [];
const renderedDiffRevisions = [];
const renderedDiffContexts = [];
const renderedDiffConnections = [];
const canceledDiffRevisions = [];
const disposedDiffRevisions = [];
const comparisonFetches = [];
const shownTooltips = [];
const measuredLabels = [];
let tooltipHideCount = 0;
// What each hide was given. The panel puts away only its own tooltip, so a rebuild or a
// claimed preview never takes a Files row's from under the pointer (mb-alff).
const tooltipHidesWithin = [];
/** Whether every hide since `since` was given the panel itself, the `#tab-git` stand-in. */
const hidWithinPanel = (since) =>
  tooltipHidesWithin.length > since &&
  tooltipHidesWithin.slice(since).every((within) => within === document.getElementById("tab-git"));
let comparisonResponder = async (revision) => ({ comparison_id: revision });
sandbox.metabrowser = {
  ...require("./sdk-ref-fixture.js").refHelpers(document),
  icons: { copy: '<svg data-icon="copy"></svg>' },
  delegateOwnerAttribute: () => ' data-mb-owner="page-owner"',
  tooltip: {
    show: (html, anchor) => shownTooltips.push({ html, anchor }),
    hide: (within) => {
      tooltipHideCount += 1;
      tooltipHidesWithin.push(within);
    },
  },
  ensureAsset: async () => {},
  ensureKindAssets: async (kind) => {
    ensuredKinds.push(kind);
    diffAssetsLoaded = true;
  },
  getRegisteredView: (kind, view) => {
    if (!diffAssetsLoaded || kind !== "diff" || view !== "diff") {
      return null;
    }
    return {
      render: async (host, context) => {
        renderedDiffConnections.push(host.isConnected);
        renderedDiffRevisions.push(context.revision);
        // What the view was given, but not the page's place for its summary itself: holding
        // that element would hold the whole staged page, which C2 checks is let go.
        renderedDiffContexts.push({
          ...context,
          summaryHost: context.summaryHost
            ? { className: context.summaryHost.className }
            : undefined,
        });
        await context.raw;
        return {
          cancelPending: () => canceledDiffRevisions.push(context.revision),
          dispose: () => disposedDiffRevisions.push(context.revision),
        };
      },
    };
  },
  fetchPluginData: async (plugin, route, params, options) => {
    comparisonFetches.push({ plugin, route, params, signal: options?.signal });
    return comparisonResponder(params.revision);
  },
  perf: {
    measure: (label, fn) => {
      measuredLabels.push(label);
      return fn();
    },
    measureAsync: (label, fn) => {
      measuredLabels.push(label);
      return fn();
    },
  },
};

// Stubbed network. Each entry is url-prefix -> payload.
const responses = new Map();
let fetchCount = 0;
const fetchRequests = [];
/** The commit sizes asked for, by commit ID, counted apart from the detail work. */
const sizeRequests = [];
sandbox.fetch = async (url, options) => {
  // A commit's size, which a commit's page and its hover card ask for beside its detail
  // (git/change_size.py): measured, so the panel keeps it, as a real answer is kept.
  const sized = /^\/api\/git\/commit-size\/([0-9a-f]{40})$/.exec(url);
  if (sized === null) {
    fetchCount += 1;
    fetchRequests.push({ url, signal: options?.signal });
  } else {
    sizeRequests.push(sized[1]);
  }
  if (sized !== null && !responses.has(url)) {
    const size = {
      base: null,
      head: sized[1],
      state: "measured",
      reason: null,
      commits: 1,
      pushed_bytes: 58_270,
      diff_bytes: 198_540,
    };
    return { ok: true, status: 200, json: async () => ({ is_repo: true, size }) };
  }
  for (const [prefix, payload] of responses) {
    if (url.startsWith(prefix)) {
      const value = typeof payload === "function" ? await payload(url, options) : payload;
      if (value && typeof value === "object" && "httpStatus" in value) {
        return {
          ok: value.httpStatus >= 200 && value.httpStatus < 300,
          status: value.httpStatus,
          json: async () => value.body || {},
        };
      }
      return { ok: true, status: 200, json: async () => value };
    }
  }
  return { ok: false, status: 404, json: async () => ({}) };
};

vm.createContext(sandbox);
// formatters.js first: the panel's ages come from that shared primitive,
// and loading the real module (not a stub) is what proves a commit's age
// is spelled exactly like a file's.
// source-freshness.js is the production module a pin loads on demand; the panel hands
// it a commit the mirror lacks.
for (const file of [
  "formatters.js",
  "git-graph.js",
  "git-history-window.js",
  "source-freshness.js",
  "git-panel.js",
]) {
  const source = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", file), "utf-8");
  vm.runInContext(source, sandbox, { filename: file });
}

const panel = sandbox.MetabrowserGitPanel;
const internals = panel._internals;
// The shared changed-files model, as its bundle installs it: what a Diff summary says of a
// change set, which a commit's hover card says of its own in the same words.
const sharedTree = require("./changed-files-tree-fixture.js").changedFilesTree();

const SHA_A = "a".repeat(40);
const SHA_B = "b".repeat(40);
const SHA_C = "c".repeat(40);
const SHA_D = "d".repeat(40);
const SHA_E = "e".repeat(40);
const SHA_F = "f".repeat(40);
const SHA_G = "1".repeat(40);

function commit(id, parents, subject, refs) {
  return {
    id,
    short_id: id.slice(0, 7),
    parent_ids: parents,
    author: { name: "Author", email: "a@example.invalid" },
    authored_at: Date.now() / 1000 - 3600,
    committed_at: Date.now() / 1000 - 3600,
    subject,
    ...(refs ? { refs } : {}),
  };
}

function historyPage(page, commits, total, headRevision) {
  const nextPage = page + 1;
  const hasMore = nextPage * sandbox.METABROWSER_SETTINGS.GIT_LOG_LIMIT < total;
  return {
    is_repo: true,
    page,
    commits,
    cursor: hasMore ? `history:${nextPage}` : null,
    has_more: hasMore,
    page_cursor: `history:${page}`,
    previous_cursor: page > 0 ? `history:${page - 1}` : null,
    scope: "all",
    scope_refs: [],
    scope_fingerprint: "deep-scope",
    graph_checkpoint: {
      version: 1,
      prior_swimlanes: page > 0 ? [{ id: commits[0].id, color: "var(--git-ref-remote)" }] : [],
      color_index: -1,
      head_revision: headRevision,
      scope_fingerprint: "deep-scope",
    },
  };
}

/**
 * Append a synthetic page while preserving the production checkpoint
 * contract. Tests that call appendPage directly still have to provide the
 * exact boundary state the server would have emitted.
 */
function appendTestPage(commits, cursor) {
  const current = internals.stateForTests();
  const page = current.nextPageNumber;
  let priorSwimlanes = [];
  let colorIndex = -1;
  if (page > 0) {
    const previous = current.pageCache.peek(page - 1);
    if (!previous) {
      throw new Error(`Test page ${page} has no cached predecessor`);
    }
    const result = sandbox.MetabrowserGitGraph.computeSwimlanes(previous.commits, {
      priorSwimlanes: previous.checkpoint.priorSwimlanes,
      colorIndex: previous.checkpoint.colorIndex,
      headRevision: current.headRevision,
      refColors: new Map(),
      rowStart: previous.commits.length,
      rowEnd: previous.commits.length,
    });
    priorSwimlanes = result.trailingSwimlanes;
    colorIndex = result.colorIndex;
  }
  const scopeFingerprint = current.scopeFingerprint || "test-scope";
  internals.appendPage(commits, cursor, {
    is_repo: true,
    page,
    commits,
    cursor,
    has_more: cursor !== null,
    page_cursor: `test:${page}`,
    previous_cursor: page > 0 ? `test:${page - 1}` : null,
    scope: "all",
    scope_refs: [],
    scope_fingerprint: scopeFingerprint,
    graph_checkpoint: {
      version: 1,
      prior_swimlanes: priorSwimlanes,
      color_index: colorIndex,
      head_revision: current.headRevision,
      scope_fingerprint: scopeFingerprint,
    },
  });
}

function keyboardEvent(key, options = {}) {
  return {
    key,
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    isComposing: false,
    defaultPrevented: false,
    repeat: false,
    ...options,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
}

async function run() {
  let commitLoadingSession;
  // ── Ref badges ─────────────────────────────────────────────
  {
    const html = internals.renderRefBadges([
      { id: "refs/heads/main", name: "main", kind: "branch", is_head: true },
      { id: "refs/remotes/upstream/trunk", name: "upstream/trunk", kind: "remote" },
      { id: "refs/tags/v1", name: "v1", kind: "tag" },
    ]);
    assertContains("badges: head branch is marked", html, "git-ref-head");
    assertContains("badges: remote kind class", html, "git-ref-remote");
    assertContains("badges: tag kind class", html, "git-ref-tag");
    for (const ref of ["refs/heads/main", "refs/remotes/upstream/trunk", "refs/tags/v1"]) {
      assertContains("badges: menu keeps exact ref", html, `&quot;ref&quot;:&quot;${ref}&quot;`);
    }
    assertNotContains("badges: no hover copy", html, "data-mb-copy");
    const longName = `feature/${"long-name-".repeat(30)}←<literal>`;
    const longChip = internals.renderRefBadges([
      { id: `refs/heads/${longName}`, name: longName, kind: "branch" },
    ]);
    assertContains(
      "badges: visual clipping never truncates the name",
      longChip,
      `&quot;name&quot;:&quot;${longName.replace(/</g, "&lt;").replace(/>/g, "&gt;")}&quot;`,
    );
    assertEqual("badges: none renders nothing", internals.renderRefBadges([]), "");
  }

  // ── Escaping ───────────────────────────────────────────────
  {
    const html = internals.renderRefBadges([
      { id: "x", name: "<img src=x onerror=alert(1)>", kind: "branch" },
    ]);
    // Ref names come from the repository, which is not necessarily
    // trusted input — a branch name is whatever someone pushed.
    assertNotContains("escaping: raw tag in badge", html, "<img");
    assertContains("escaping: entity-encoded", html, "&lt;img");

    const fileHtml = internals.renderFileRow({
      path: '"><script>bad()</script>',
      status: "modified",
      additions: 1,
      deletions: 0,
    });
    assertNotContains("escaping: raw script in file row", fileHtml, "<script>");
  }

  // ── File rows ──────────────────────────────────────────────
  {
    const normal = internals.renderFileRow({
      path: "src/a.js",
      status: "modified",
      additions: 4,
      deletions: 2,
    });
    assertContains("file row: native button", normal, "<button");
    assertContains("file row: explicit button type", normal, 'type="button"');
    assertContains("file row: navigable carries data-path", normal, 'data-path="src/a.js"');
    assertNotContains("file row: no synthetic button role", normal, 'role="button"');
    assertContains("file row: additions", normal, "+4");
    assertContains("file row: deletions", normal, "−2");

    const outside = internals.renderFileRow({
      path: "other/b.js",
      status: "modified",
      additions: 1,
      deletions: 1,
      outside_root: true,
    });
    // Outside the served root: shown, because omitting it would
    // misreport the commit, but not navigable.
    assertContains("file row: outside root is inert", outside, "git-commit-file-inert");
    assertNotContains("file row: outside root has no data-path", outside, "data-path");

    const deleted = internals.renderFileRow({
      path: "gone.js",
      status: "deleted",
      additions: 0,
      deletions: 9,
    });
    // A deleted file has nothing to open at the current revision.
    assertContains("file row: deleted is inert", deleted, "git-commit-file-inert");
    // Its lines are the brief change line of its totals, the zero one left out (mb-ox6a).
    assertContains(
      "file row: a file's lines leave out a zero total",
      deleted,
      '<span class="change-line"><span class="change-line-stats"><span class="diff-stat-del">−9</span></span></span>',
    );
    assertNotContains("file row: no +0", deleted, "+0");
    assertNotContains("file row: deleted has no data-path", deleted, "data-path");

    const binary = internals.renderFileRow({
      path: "img.png",
      status: "modified",
      additions: null,
      deletions: null,
      binary: true,
    });
    assertContains("file row: binary label", binary, "binary");
    assertNotContains("file row: binary has no line counts", binary, "+0");

    const renamed = internals.renderFileRow({
      path: "new.js",
      old_path: "old.js",
      status: "renamed",
      additions: 0,
      deletions: 0,
    });
    assertContains("file row: rename shows both paths", renamed, "old.js");
    assertContains("file row: rename arrow", renamed, "→");
  }

  // ── Commit-summary tooltip ─────────────────────────────────
  {
    const detail = {
      commit: commit(SHA_A, [], "the <subject>", [
        { id: "refs/heads/main", name: "main", kind: "branch" },
        { id: "refs/tags/v1", name: "v1", kind: "tag" },
      ]),
      body: "the long body must stay out of a bounded tooltip",
      stats: {
        files_changed: 32,
        files_modified: 28,
        files_added: 4,
        files_deleted: 0,
        additions: 1921,
        deletions: 160,
      },
      files: [],
      files_truncated: false,
    };
    const html = internals.renderCommitTooltip(detail);
    assertContains("tooltip: compact summary root", html, "git-commit-summary-compact");
    assertContains("tooltip: escaped subject", html, "the &lt;subject&gt;");
    assertContains("tooltip: author", html, "Author");
    assertContains("tooltip: short revision", html, SHA_A.slice(0, 7));
    assertContains("tooltip: copy identity glyph", html, 'data-icon="copy"');
    assertContains("tooltip: refs use the history badge", html, "git-ref-local");
    assertContains("tooltip: tags use the history badge", html, "git-ref-tag");
    assertContains("tooltip: refs stay beside the revision", html, "main");
    const identityStart = html.indexOf('<span class="git-commit-identity">');
    const identityEnd = html.indexOf("</span>", html.indexOf("git-commit-refs", identityStart));
    assertTrue(
      "tooltip: identity owns revision and refs",
      identityStart >= 0 &&
        html.indexOf("git-commit-revision", identityStart) < identityEnd &&
        html.indexOf("git-commit-refs", identityStart) < identityEnd,
    );
    // The hover card says a commit's changes as a commit's page does: its size line, the file
    // count bold in the line's ink (docs/design-system.md, "Change Size Line"), then the
    // brief change line in the Diff summary's words and paint, through its parts and painter
    // (formatters.js, `changeSummary` and `countPartsHtml`): the summary's order, A, D, M,
    // each status count, number and letter, one span that is the status primitive and bold
    // (mb-8iwn), and the commas and dots muted, each dot one item with the group before it
    // (mb-khm6).
    const format = sandbox.MetabrowserFormatters.formatInteger;
    assertEqual(
      "tooltip: the size line says the file count",
      sizeLineText(html),
      "32 files changed",
    );
    assertContains(
      "tooltip: the size line's count is a bold number in the line's ink",
      html,
      '<span class="change-size-line"><span class="summary-number">32</span> files changed</span>',
    );
    assertEqual(
      "tooltip: the change line reads as the Diff summary's header",
      changeLineText(html),
      `4 A, 28 M·+${format(1921)}−160`,
    );
    assertContains(
      "tooltip: the change line, painted",
      html,
      '<span class="git-commit-change-line" aria-hidden="true">' +
        // The brief change line, the one component for "4 A, 28 M · +1,921 −160" (mb-9ekj).
        '<span class="change-line"><span class="change-line-group"><span class="change-line-statuses">' +
        '<span class="summary-status-count file-change-status" data-file-status="added">' +
        '<span class="summary-number">4</span> A</span>' +
        '<span class="summary-punctuation">,</span> ' +
        '<span class="summary-status-count file-change-status" data-file-status="modified">' +
        '<span class="summary-number">28</span> M</span></span>' +
        '<span class="summary-punctuation" aria-hidden="true">·</span></span>' +
        '<span class="change-line-stats">' +
        `<span class="diff-stat-add">+${format(1921)}</span>` +
        '<span class="diff-stat-del">−160</span></span></span></span></div>',
    );
    assertNotContains(
      "tooltip: zero deleted files are omitted",
      html,
      'data-file-status="deleted"',
    );
    assertContains(
      "tooltip: a screen reader is told the change line in words",
      html,
      `<span class="visually-hidden">4 added, 28 modified; ${format(1921)} lines added, 160 deleted</span>`,
    );
    // The same counts as the Diff summary says them, from the shared changed-files model.
    const said = sharedTree.describeChanges(
      { files: 32, additions: 1921, deletions: 160, exact: true },
      [...Array(4).fill("added"), ...Array(28).fill("modified")],
      format,
    );
    assertEqual(
      "tooltip: the change line is the Diff summary's, word for word",
      [changeLineText(html), html.includes(`>${said.line.label}</span>`)],
      [said.line.text.replaceAll(" · ", "·").replace(" \u2212", "\u2212"), true],
    );
    // Once the commit's size is known, the size line says it: what Git pushes and the
    // patch's size, each in the Files navigation's size style with its unit.
    const sized = internals.renderCommitSummary(detail, {
      compact: true,
      size: {
        base: SHA_B,
        head: SHA_A,
        state: "measured",
        reason: null,
        commits: 1,
        pushed_bytes: 58_270,
        diff_bytes: 198_540,
      },
    });
    assertEqual(
      "tooltip: a known size is on the size line",
      sizeLineText(sized),
      "32 files changed · 56.9 KB compressed (193.9 KB raw diff)",
    );
    assertContains(
      "tooltip: the size's numbers and units use the Files style",
      sized,
      '<span class="size">56.9 KB</span> compressed (<span class="size">193.9 KB</span> raw diff)',
    );
    assertContains("tooltip: the size says what it is", sized, "what Git pushes for this change");
    const merged = internals.renderCommitSummary(detail, {
      compact: true,
      size: {
        base: SHA_B,
        head: SHA_A,
        state: "measured",
        reason: null,
        commits: 3,
        pushed_bytes: 900,
        diff_bytes: 1_400,
      },
    });
    assertEqual(
      "tooltip: a merge says the commits it brings in",
      sizeLineText(merged),
      "3 commits · 32 files changed · 900 B compressed (1.4 KB raw diff)",
    );
    const unmeasured = internals.renderCommitSummary(detail, {
      compact: true,
      size: {
        base: null,
        head: SHA_A,
        state: "unknown",
        reason: "parent_unavailable",
        commits: null,
        pushed_bytes: null,
        diff_bytes: null,
      },
    });
    assertEqual(
      "tooltip: a size that cannot be known is left out",
      sizeLineText(unmeasured),
      "32 files changed",
    );
    assertNotContains("tooltip: no old per-status tint", html, "git-commit-file-status-");
    assertNotContains("tooltip: no old units", html, "git-commit-stat-unit");
    const metaStart = html.indexOf('<div class="git-commit-meta">');
    const metaEnd = html.indexOf("</div>", metaStart);
    const statsStart = html.indexOf('<div class="git-commit-change-stats">');
    assertTrue(
      "tooltip: the change line is below the identity metadata",
      metaStart >= 0 && metaEnd > metaStart && statsStart > metaEnd,
    );
    assertNotContains("tooltip: omits long body", html, "long body");
    assertNotContains("tooltip: has no interactive copy button", html, "<button");
    assertNotContains("tooltip: has no copy behavior", html, "data-mb-copy");

    const unknown = internals.renderCommitTooltip({
      ...detail,
      stats: {},
      files_truncated: true,
    });
    assertEqual(
      "tooltip: unknown counts stay unknown, each family kept",
      changeLineText(unknown),
      "? A, ? D, ? M·+?−?",
    );
    assertContains(
      "tooltip: unknown counts are said as unknown",
      unknown,
      '<span class="visually-hidden">? added, ? deleted, ? modified; line counts unknown</span>',
    );
    const one = internals.renderCommitTooltip({
      ...detail,
      stats: {
        files_changed: 1,
        files_modified: 0,
        files_added: 0,
        files_deleted: 1,
        additions: 0,
        deletions: 1,
      },
    });
    assertEqual("tooltip: one file", changeLineText(one), "1 D·−1");
    assertEqual("tooltip: one file, its size line", sizeLineText(one), "1 file changed");
    assertContains("tooltip: one file, in words", one, ">1 deleted; 1 line deleted</span>");
    const empty = internals.renderCommitTooltip({
      ...detail,
      stats: {
        files_changed: 0,
        files_modified: 0,
        files_added: 0,
        files_deleted: 0,
        additions: 0,
        deletions: 0,
      },
    });
    assertEqual("tooltip: no files", changeLineText(empty), "0 lines");
    assertEqual("tooltip: no files, its size line", sizeLineText(empty), "0 files changed");
  }
  internals.setStateForTests({ ...internals.emptyState(), selectedId: SHA_A });
  await internals.renderCommitDetail({
    is_repo: true,
    commit: commit(SHA_A, [SHA_B], "a commit", [
      { id: "refs/heads/main", name: "main", kind: "branch", is_head: true },
    ]),
    body: "explanatory body\n\nsecond paragraph",
    stats: {
      files_changed: 2,
      files_modified: 1,
      files_added: 1,
      files_deleted: 0,
      additions: 5,
      deletions: 1,
    },
    files: [
      { path: "one.js", status: "modified", additions: 5, deletions: 1 },
      { path: "two.js", status: "added", additions: 0, deletions: 0 },
    ],
    files_truncated: false,
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertContains("detail: subject", previewHtml, "a commit");
  assertContains("detail: short sha", previewHtml, SHA_A.slice(0, 7));
  assertContains(
    "detail: revision uses the copyable identifier group",
    previewHtml,
    "git-commit-revision",
  );
  assertContains(
    "detail: revision uses the shared copy delegate",
    previewHtml,
    'data-mb-copy="text"',
  );
  assertContains(
    "detail: revision copies the full sha",
    previewHtml,
    `data-mb-copy-text="${SHA_A}"`,
  );
  assertContains(
    "detail: revision copy carries the page's owner mark",
    previewHtml,
    `data-mb-copy-text="${SHA_A}" data-mb-owner="page-owner"`,
  );
  assertContains(
    "detail: revision copy has an accessible name",
    previewHtml,
    'aria-label="Copy revision"',
  );
  assertContains("detail: revision uses the shared copy icon", previewHtml, 'data-icon="copy"');
  assertContains(
    "detail: body preserves authored newlines",
    previewHtml,
    "explanatory body\n\nsecond paragraph",
  );
  assertContains("detail: ref badge", previewHtml, "main");
  assertContains(
    "detail: summary has one component root",
    previewHtml,
    '<section class="git-commit-summary page-reading-column"',
  );
  // The page's Diff summary takes the change stats' place (mb-pb35): the summary holds the
  // place, the diff below draws it there, and no counts of the panel's own are drawn. Until
  // it does, and where it is not drawn, the place says the commit's totals in one line, worded
  // and painted as the diff's line is (A6 of review A on #470), through the same parts and
  // painter: its dot one item with the count before it, and said as a comma (A5 of review A
  // on #479); the spaces around the dot are written, so it reads as one line without the
  // diff plugin's stylesheet too (B3 of review B on #479).
  assertContains(
    "detail: summary holds the Diff summary's place, with the commit's line totals",
    previewHtml,
    '<div class="git-commit-diff-summary metabrowser-diff-host page-header-line">' +
      '<div class="diff-summary">' +
      '<span class="change-line"><span class="change-line-stats"><span class="diff-stat-add">+5</span>' +
      '<span class="diff-stat-del">−1</span></span></span></div></div>',
  );
  // The file count is on the page header's size line, above the Diff summary's place
  // (docs/design-system.md, "Change Size Line"), with the size once it is asked for.
  assertContains(
    "detail: the size line above the Diff summary says the file count",
    previewHtml,
    '<div class="git-commit-size page-header-line page-header-size"><span class="change-size-line">' +
      '<span class="summary-number">2</span> files changed',
  );
  assertTrue(
    "detail: the size line is above the Diff summary's place",
    previewHtml.indexOf("git-commit-size") < previewHtml.indexOf("git-commit-diff-summary"),
  );
  assertNotContains(
    "detail: summary draws no change stats of its own",
    previewHtml,
    "git-commit-change-stats",
  );
  assertContains(
    "detail: uses the shared page heading",
    previewHtml,
    '<h1 class="git-commit-subject page-heading"',
  );
  const summaryStart = previewHtml.indexOf(
    '<section class="git-commit-summary page-reading-column"',
  );
  const summaryEnd = previewHtml.indexOf("</section>", summaryStart);
  assertTrue(
    "detail: component owns subject, metadata, refs, and description",
    summaryStart >= 0 &&
      [
        "git-commit-subject",
        "git-commit-byline",
        "git-commit-refs",
        "git-commit-ages",
        "git-commit-body",
      ].every((part) => {
        const at = previewHtml.indexOf(part, summaryStart);
        return at >= 0 && at < summaryEnd;
      }),
  );
  // The page's header is a pull request's, in its order (docs/design-system.md, "Page
  // Headers"): the subject, then one line each for the author, drawn by the shell's identity
  // with the person glyph in its avatar's box, the revision and its refs, where a pull request
  // has its branches, and the age, where it has its row of ages; then the Diff summary. The
  // hover card keeps its one line of metadata.
  assertContains(
    "detail: the summary's header is a page header",
    previewHtml,
    '<div class="git-commit-header page-header">',
  );
  const lines = [
    '<h1 class="git-commit-subject page-heading">',
    '<div class="git-commit-byline page-header-line"><span class="actor-identity">' +
      '<span class="actor-avatar" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"',
    '<div class="git-commit-revision-line page-header-line"><span class="git-commit-identity">' +
      '<span class="git-commit-revision"><span class="git-commit-sha">',
    '<div class="git-commit-ages page-header-line">Committed <span class="git-commit-age ',
    '<div class="git-commit-diff-summary metabrowser-diff-host page-header-line">',
  ].map((line) => previewHtml.indexOf(line, summaryStart));
  assertTrue(
    "detail: the header's lines are the author, the revision, the age, then the Diff summary",
    lines.every((at, index) => at >= 0 && (index === 0 || at > lines[index - 1])),
  );
  assertContains(
    "detail: the author's name follows the person glyph in its box, bold",
    previewHtml,
    '<circle cx="12" cy="12" r="10"/></svg></span><strong class="actor-name git-commit-author">',
  );
  assertNotContains(
    "detail: the page's header has no hover card's line of metadata",
    previewHtml.slice(summaryStart, summaryEnd),
    "git-commit-meta",
  );
  // The commit's files are presented by the diff view mounted below, so
  // the panel keeps only what that view cannot show: a host for it, the
  // files outside the served root, and any bound on the comparison.
  assertContains("detail: mounts the diff host", previewHtml, "git-commit-diff");
  assertEqual("detail: loads fresh diff assets", ensuredKinds, ["diff"]);
  assertEqual("detail: renders after loading diff assets", renderedDiffRevisions, [SHA_A]);
  assertEqual("detail: diff renders in the connected staging layer", renderedDiffConnections, [
    true,
  ]);
  assertEqual(
    "detail: successful handoff removes its hidden staging wrapper",
    document.querySelectorAll(".preview-file-stage").length,
    0,
  );
  assertEqual("detail: prepared comparison reaches the view", await renderedDiffContexts[0].raw, {
    comparison_id: SHA_A,
  });
  assertTrue(
    "detail: the diff draws its Diff summary in the summary's place",
    String(renderedDiffContexts[0].summaryHost?.className ?? "").includes(
      "git-commit-diff-summary",
    ),
  );
  // The commit's own totals go to the diff, whose summary says them where the comparison's
  // list is cut short at its bound (A3 of review A on #470).
  assertEqual(
    "detail: the diff is given the commit's totals",
    renderedDiffContexts[0].summaryTotals,
    {
      files: 2,
      additions: 5,
      deletions: 1,
      exact: true,
    },
  );
  assertNotContains("detail: no truncation note", previewHtml, "only some of them are shown");
  await internals.renderCommitDetail({
    is_repo: true,
    commit: commit(SHA_A, [], "outside commit"),
    body: "",
    stats: { files_changed: 2, additions: 1, deletions: 1 },
    files: [
      { path: "inside.js", status: "modified", additions: 1, deletions: 0 },
      { path: "../outside.js", status: "modified", additions: 0, deletions: 1, outside_root: true },
    ],
    files_truncated: false,
  });
  // Files the server cannot open are still reported; hiding them would
  // misreport what the commit changed.
  assertContains("detail: names files outside the folder", previewHtml, "outside this folder");
  assertContains(
    "detail: the count of files outside the folder is a bold number",
    previewHtml,
    '<div class="git-commit-files-summary"><span><span class="summary-number">1</span> file outside this folder</span></div>',
  );
  assertContains("detail: lists the outside file", previewHtml, "outside.js");
  assertNotContains("detail: does not relist inside files", previewHtml, "inside.js");
  await internals.renderCommitDetail({
    is_repo: true,
    commit: commit(SHA_A, [], "big commit"),
    body: "",
    stats: { files_changed: 900, additions: 1, deletions: 1 },
    files: [{ path: "one.js", status: "modified", additions: 1, deletions: 1 }],
    files_truncated: true,
  });
  // A silently bounded diff reads as a complete one, which is the worse
  // failure — so the bound has to be stated, with the real total.
  assertContains("detail: truncation is stated", previewHtml, "only some of them are shown");
  assertContains("detail: truncation names the total", previewHtml, "900");
  // A commit past the diff's bound on files: its summary is handed the whole commit's
  // totals, which the server counts before it caps the list, not the list's own (A3 of
  // review A on #470).
  assertEqual(
    "detail: a truncated commit's diff is given the whole commit's totals",
    renderedDiffContexts.at(-1).summaryTotals,
    { files: 900, additions: 1, deletions: 1, exact: true },
  );
  assertContains(
    "detail: a truncated commit's size line says the whole commit's file count",
    previewHtml,
    '<span class="change-size-line"><span class="summary-number">900</span> files changed',
  );
  // A detail with no count of files has no line, and its empty place takes no room.
  await internals.renderCommitDetail({
    is_repo: true,
    commit: commit(SHA_A, [], "uncounted commit"),
    body: "",
    stats: {},
    files: [],
    files_truncated: false,
  });
  assertContains(
    "detail: an uncounted commit's place is empty",
    previewHtml,
    '<div class="git-commit-diff-summary metabrowser-diff-host page-header-line"></div>',
  );
  assertEqual(
    "detail: an uncounted commit's diff is given no totals",
    renderedDiffContexts.at(-1).summaryTotals,
    undefined,
  );

  // ── Paging appends and keeps lanes continuous ──────────────
  {
    internals.setStateForTests(internals.emptyState());
    appendTestPage([commit(SHA_A, [SHA_B], "tip"), commit(SHA_B, [SHA_C], "middle")], "cursor-1");
    const afterFirst = internals.stateForTests();
    assertEqual("paging: first page rows", afterFirst.rows.length, 2);
    assertEqual("paging: cursor stored", afterFirst.cursor, "cursor-1");
    appendTestPage([commit(SHA_C, [], "root")], null);
    const afterSecond = internals.stateForTests();
    assertEqual("paging: rows accumulate", afterSecond.rows.length, 3);
    assertEqual("paging: end of history clears the cursor", afterSecond.cursor, null);
    // The third row must have inherited the lane from the previous page,
    // or the graph would restart at column zero mid-scroll.
    assertEqual(
      "paging: continuity across the boundary",
      afterSecond.rows[2].inputSwimlanes.map((lane) => lane.id),
      [SHA_C],
    );
    // Rows are independent: each gutter is exactly its own row's graph,
    // so a later page cannot change how an earlier row lays out. That
    // independence is what lets a page be appended rather than
    // triggering a rebuild of the whole history.
    // Rows are independent — each gutter is exactly its own row's graph
    // — so a later page cannot change how an earlier row lays out. That
    // independence is what lets a page be appended to the rendered list
    // instead of rebuilding the whole history on every "load more".
    assertEqual(
      "paging: a page lays out only its requested range",
      internals.rowsForRange(2, 3).length,
      1,
    );
  }

  // ── History retention is explicitly bounded ───────────────
  {
    internals.setStateForTests(internals.emptyState());
    appendTestPage([commit(SHA_A, [SHA_B], "one"), commit(SHA_B, [SHA_C], "two")], "cursor-1");
    appendTestPage([commit(SHA_C, [SHA_D], "three"), commit(SHA_D, [], "four")], "cursor-2");
    const continuous = internals.stateForTests();
    assertEqual("continuous: every discovered row remains logical", continuous.rowCount, 4);
    assertEqual("continuous: decoded pages stay bounded", continuous.pageCache.size, 2);
    assertEqual("continuous: pagination continues", continuous.cursor, "cursor-2");

    const container =
      document.getElementById("tab-git") ??
      document.register("tab-git", document.createElement("div"));
    internals.renderPanel();
    assertEqual(
      "continuous: mounted rows stay bounded",
      container.querySelectorAll(".git-graph-row").length,
      3,
    );
    assertNotContains(
      "continuous: no product cutoff is disclosed",
      container.textContent,
      "newest",
    );
  }

  // ── Deep history reaches its real end and replays after eviction ──
  {
    const total = 1003;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 1).toString(16).padStart(40, "0"),
    );
    const deepCommits = revisions.map((revision, index) =>
      commit(
        revision,
        index + 1 < total ? [revisions[index + 1]] : [],
        `deep commit ${index}`,
        index === 0
          ? [{ id: "refs/heads/main", name: "main", kind: "branch", is_head: true }]
          : undefined,
      ),
    );
    const deep = internals.emptyState();
    deep.headRevision = revisions[0];
    internals.setStateForTests(deep);
    for (let page = 0; page * 2 < total; page += 1) {
      const commits = deepCommits.slice(page * 2, page * 2 + 2);
      const wire = historyPage(page, commits, total, revisions[0]);
      internals.appendPage(commits, wire.cursor, wire);
    }
    assertEqual("deep: logical history crosses one thousand rows", deep.rowCount, total);
    assertTrue("deep: real end is distinct from an omitted page", deep.endReached);
    assertEqual(
      "deep: final commit is reachable",
      internals.rowsForRange(1002, 1003)[0].row.commit.id,
      revisions[1002],
    );
    assertEqual("deep: decoded cache remains bounded at the real end", deep.pageCache.size, 2);

    const requestStart = fetchRequests.length;
    responses.clear();
    responses.set("/api/git/log", (url) => {
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      const commits = deepCommits.slice(page * 2, page * 2 + 2);
      return historyPage(page, commits, total, revisions[0]);
    });
    const panelContainer = document.byId.get("tab-git");
    document.byId.delete("tab-git");
    try {
      assertTrue("deep: evicted first page replays", await internals.ensurePageLoaded(0));
    } finally {
      if (panelContainer) {
        document.byId.set("tab-git", panelContainer);
      }
    }
    assertEqual(
      "deep: a visited page replays in one request, not one per page",
      fetchRequests.length - requestStart,
      1,
    );
    assertEqual(
      "deep: replay restores the first exact commit",
      internals.rowsForRange(0, 1)[0].row.commit.id,
      revisions[0],
    );
    assertEqual("deep: replay still keeps the decoded cache bounded", deep.pageCache.size, 2);
    assertTrue(
      "deep: replay walks page handles rather than offset cursors",
      fetchRequests.slice(requestStart).every((request) => !request.url.includes("skip=")),
    );
  }

  // ── A missing visible page is replayed in place ──────────────
  {
    const container = document.getElementById("tab-git");
    container.clientHeight = 44;
    container.scrollTop = 0;
    const total = 6;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 2000).toString(16).padStart(40, "0"),
    );
    const commits = revisions.map((revision, index) =>
      commit(
        revision,
        index + 1 < total ? [revisions[index + 1]] : [],
        `replay commit ${index}`,
        index === 0
          ? [{ id: "refs/heads/main", name: "main", kind: "branch", is_head: true }]
          : undefined,
      ),
    );
    const replayed = internals.emptyState();
    replayed.headRevision = revisions[0];
    internals.setStateForTests(replayed);
    for (let page = 0; page < 3; page += 1) {
      const pageCommits = commits.slice(page * 2, page * 2 + 2);
      const wire = historyPage(page, pageCommits, total, revisions[0]);
      internals.appendPage(pageCommits, wire.cursor, wire);
    }
    assertTrue("replay window: first page begins evicted", !replayed.pageCache.peek(0));
    responses.clear();
    responses.set("/api/git/log", (url) => {
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = Number(cursor?.split(":")[1] ?? 0);
      const pageCommits = commits.slice(page * 2, page * 2 + 2);
      return historyPage(page, pageCommits, total, revisions[0]);
    });
    internals.renderPanel();
    // A pending page shows the shape of the rows it stands in for, and
    // names itself only to a screen reader. See design-system.md,
    // "Loading States Are Shapes, Not Sentences".
    assertContains(
      "replay window: missing rows show a skeleton",
      container.innerHTML,
      "git-history-skeleton",
    );
    assertNotContains(
      "replay window: missing rows carry no visible loading text",
      container.textContent,
      "Loading history",
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    await new Promise((resolve) => setTimeout(resolve, 0));
    const rows = container.querySelectorAll(".git-graph-row");
    assertEqual("replay window: exact first row returns", rows[0].dataset.revision, revisions[0]);
    assertEqual("replay window: visible range fills after replay", rows.length, 3);
    assertEqual("replay window: decoded cache stays bounded", replayed.pageCache.size, 2);
    container.clientHeight = undefined;
    container.scrollTop = 0;
  }

  // ── Chrome above the list does not shift the resolved window ──
  //
  // The header tally lives above `.git-graph-list` inside the shared
  // scroller, so `scrollTop` carries height the virtualized window knows
  // nothing about. The panel converts between the two coordinate spaces.
  // Without that conversion the `scrollTop` written back on a segment
  // rebase lands short by the tally's height, which is what this pins.
  {
    const container = document.getElementById("tab-git");
    const deepRows = 400;
    const revisions = Array.from({ length: deepRows }, (_value, index) =>
      (index + 9000).toString(16).padStart(40, "0"),
    );
    const commits = revisions.map((revision, index) =>
      commit(revision, index + 1 < deepRows ? [revisions[index + 1]] : [], `origin ${index}`),
    );

    /**
     * Scroll deep enough to force a segment rebase and report the
     * `scrollTop` the panel writes back.
     *
     * @param {number} chrome height of the tally above the list
     * @returns {number}
     */
    const rebasedScrollTop = async (chrome) => {
      container.clientHeight = 44;
      container.scrollTop = 0;
      const fresh = internals.emptyState();
      fresh.pageCache.put({
        page: 0,
        startOrdinal: 0,
        commits,
        checkpoint: {
          version: 1,
          priorSwimlanes: [],
          colorIndex: -1,
          headRevision: revisions[0],
          scopeFingerprint: "scope",
        },
        pageCursor: "page-0",
        nextCursor: null,
        previousCursor: null,
      });
      fresh.rowCount = commits.length;
      fresh.virtualWindow.setRowCount(commits.length);
      fresh.scopeFingerprint = "scope";
      internals.setStateForTests(fresh);
      internals.renderPanel();
      await new Promise((resolve) => setTimeout(resolve, 0));
      const summary = container.querySelector(".git-history-summary");
      summary.offsetHeight = chrome;
      internals.invalidateHistoryOrigin();
      // Past the later overscan edge, so the segment must rebase.
      container.scrollTop = 22 * 300 + chrome;
      internals.renderVirtualRows();
      await new Promise((resolve) => setTimeout(resolve, 0));
      return container.scrollTop;
    };

    const withoutChrome = await rebasedScrollTop(0);
    const withChrome = await rebasedScrollTop(30);
    assertEqual("scroll origin: chrome above the list is measured", internals.historyOrigin(), 30);
    assertTrue(
      "scroll origin: the fixture actually rebased",
      withoutChrome !== 22 * 300 && withoutChrome > 0,
    );
    assertEqual(
      "scroll origin: a rebase writes back through the tally's height",
      withChrome,
      withoutChrome + 30,
    );

    const summary = container.querySelector(".git-history-summary");
    summary.offsetHeight = 0;
    internals.invalidateHistoryOrigin();
    container.clientHeight = undefined;
    container.scrollTop = 0;
  }

  // ── The Commits toolbar holds "Show merges" and the band below holds the tally ──
  //
  // Matching Files, Pulls, and Issues, `#nav-toolbar-git` owns the view toggle
  // ("Show merges", default off) and `#nav-metadata-git` owns the `.nav-metadata`
  // tally line, so the list starts at the panel's top.
  {
    const container = document.getElementById("tab-git");
    const toolbar = document.register("nav-toolbar-git", document.createElement("div"));
    const metadata = document.register("nav-metadata-git", document.createElement("div"));
    // As the server ships it (server.py): a navigation metadata line holding the pending
    // tally in the count's own span inside `#nav-metadata-git`.
    const shipped = document.createElement("div");
    shipped.className = "git-history-summary nav-metadata";
    metadata.appendChild(shipped);
    const revisions = [SHA_A, SHA_B];
    const fresh = internals.emptyState();
    fresh.pageCache.put({
      page: 0,
      startOrdinal: 0,
      commits: [commit(SHA_A, [SHA_B], "second"), commit(SHA_B, [], "first")],
      checkpoint: {
        version: 1,
        priorSwimlanes: [],
        colorIndex: -1,
        headRevision: revisions[0],
        scopeFingerprint: "scope",
      },
      pageCursor: "page-0",
      nextCursor: null,
      previousCursor: null,
    });
    fresh.rowCount = 2;
    fresh.virtualWindow.setRowCount(2);
    fresh.scopeFingerprint = "scope";
    // The list is in, the count is not: the pending tally sits in the count's own span,
    // where the count will be, as the Files totals hold theirs. A lone flex item sat at
    // the top of the line instead (review A1 on #435).
    internals.setStateForTests(fresh);
    container.replaceChildren();
    internals.renderPanel();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const showMergesInput = toolbar.querySelector('input[data-chip-check="show-merges"]');
    assertTrue(
      "toolbar: mounts unchecked Show merges checkbox inside .nav-toolbar-row",
      showMergesInput !== null &&
        showMergesInput.checked === false &&
        toolbar.querySelector(".nav-toolbar-row > .filter-check")?.textContent === "Show merges",
    );
    const pendingLine = metadata.querySelector(".git-history-summary");
    const pendingCount = metadata.querySelector(".git-history-summary-count");
    assertTrue(
      "toolbar: a pending tally sits in the count's own span of a metadata line",
      pendingLine?.classNames.has("nav-metadata") &&
        pendingLine.children.length === 1 &&
        pendingLine.children[0] === pendingCount &&
        pendingCount.children.length === 1 &&
        pendingCount.children[0].classNames.has("tally-pending") &&
        pendingCount.children[0].classNames.has("mb-delayed-loading"),
    );
    fresh.summary = { commitCount: 2, firstCommitAt: null };
    internals.setStateForTests(fresh);
    // A panel showing its first list: the earlier scenarios left one mounted.
    container.replaceChildren();
    internals.renderPanel();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const tally = metadata.querySelector(".git-history-summary");
    assertTrue("toolbar: the tally fills the metadata band", tally?.textContent === "2 commits");
    assertTrue(
      "toolbar: the list starts at the panel's top",
      container.querySelector(".git-history-summary") === null &&
        container.children[0]?.className === "git-graph-list",
    );
    assertEqual("toolbar: nothing above the list shifts it", internals.historyOrigin(), 0);
    // History that cannot load settles the metadata band at its height, rather than leaving
    // the pending tally pulsing over a failure, while preserving the Show merges checkbox.
    const failedState = internals.emptyState();
    failedState.failed = true;
    internals.setStateForTests(failedState);
    container.replaceChildren();
    internals.renderPanel();
    assertTrue(
      "toolbar: a failed history settles the tally and keeps the toolbar checkbox",
      metadata.textContent === "History unavailable" &&
        metadata.querySelector(".tally-pending") === null &&
        metadata.querySelector(".git-history-summary")?.classNames.has("nav-metadata-note") &&
        toolbar.querySelector('input[data-chip-check="show-merges"]') !== null,
    );
    document.byId.delete("nav-toolbar-git");
    document.byId.delete("nav-metadata-git");
    toolbar.remove();
    metadata.remove();
    internals.setStateForTests(internals.emptyState());
    internals.renderPanel();
  }

  // ── The panel mounts a logical window, not its decoded working set ──
  {
    const container = document.getElementById("tab-git");
    container.clientHeight = 44;
    container.scrollTop = 0;
    const virtualized = internals.emptyState();
    const commits = [
      commit(SHA_G, [SHA_B], "window one"),
      commit(SHA_B, [SHA_C], "window two"),
      commit(SHA_C, [SHA_D], "window three"),
      commit(SHA_D, [SHA_E], "window four"),
      commit(SHA_E, [], "window five"),
    ];
    virtualized.pageCache.put({
      page: 0,
      startOrdinal: 0,
      commits,
      checkpoint: {
        version: 1,
        priorSwimlanes: [],
        colorIndex: -1,
        headRevision: SHA_G,
        scopeFingerprint: "scope",
      },
      pageCursor: "page-0",
      nextCursor: null,
      previousCursor: null,
    });
    virtualized.rowCount = commits.length;
    virtualized.virtualWindow.setRowCount(commits.length);
    virtualized.selectedId = SHA_E;
    internals.setStateForTests(virtualized);
    internals.renderPanel();

    let rows = container.querySelectorAll(".git-graph-row");
    assertEqual("virtual panel: mounted rows obey the hard bound", rows.length, 3);
    assertEqual("virtual panel: first window starts at ordinal zero", rows[0].dataset.ordinal, "0");
    assertTrue(
      "virtual panel: unmounted selection has no false selected row",
      !rows.some((row) => row.classList.contains("selected")),
    );

    const tooltipCountBeforeUnmount = shownTooltips.length;
    let hoverAbortSignal;
    responses.set(
      `/api/git/commit/${SHA_G}`,
      (_url, options) =>
        new Promise((resolve) => {
          hoverAbortSignal = options?.signal;
          if (hoverAbortSignal?.aborted) {
            resolve({ httpStatus: 499, body: {} });
            return;
          }
          hoverAbortSignal?.addEventListener(
            "abort",
            () => resolve({ httpStatus: 499, body: {} }),
            { once: true },
          );
        }),
    );
    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertTrue("virtual panel: hover detail has a cancellation signal", hoverAbortSignal);
    rows[0].focus();
    container.scrollTop = 66;
    internals.renderVirtualRows();
    await new Promise((resolve) => setTimeout(resolve, 0));
    rows = container.querySelectorAll(".git-graph-row");
    assertEqual("virtual panel: scrolled window remains bounded", rows.length, 3);
    assertEqual("virtual panel: scrolled window advances ordinals", rows[0].dataset.ordinal, "2");

    // WebKit can clamp the outer scroller to 0 during window DOM updates unless height is
    // held and scrollTop is restored. Verify both the min-height hold and scrollTop restore
    // on recycled in-place window updates and on full list replaceChildren rebuilds.
    const list = container.querySelector(".git-graph-list");
    const windowHost = list.querySelector(".git-history-window");
    const origReplaceChildren = list.replaceChildren.bind(list);
    const origInsertBefore = windowHost.insertBefore.bind(windowHost);
    let replaceCalls = 0;
    let insertCalls = 0;
    let minHeightDuringRecycle = "";
    let minHeightDuringReplace = "";
    list.replaceChildren = (...nodes) => {
      replaceCalls += 1;
      minHeightDuringReplace = list.style.minHeight || "";
      container.scrollTop = 0;
      return origReplaceChildren(...nodes);
    };
    windowHost.insertBefore = (child, before) => {
      insertCalls += 1;
      minHeightDuringRecycle = list.style.minHeight || "";
      container.scrollTop = 0;
      return origInsertBefore(child, before);
    };
    try {
      container.scrollTop = 22;
      internals.renderVirtualRows();
      assertEqual(
        "virtual panel: scrolling into a new range recycles host without replacing list",
        replaceCalls,
        0,
      );
      assertTrue("virtual panel: scrolling into a new range inserts entered rows", insertCalls > 0);
      assertTrue(
        "virtual panel: holds a non-zero min-height while recycling window children",
        Number.parseFloat(minHeightDuringRecycle) > 0,
      );
      assertEqual(
        "virtual panel: restores scroller scrollTop when window mutation clamps it",
        container.scrollTop,
        22,
      );
      origReplaceChildren();
      internals.renderVirtualRows(true);
      assertEqual(
        "virtual panel: rebuilding detached parts calls replaceChildren",
        replaceCalls,
        1,
      );
      assertTrue(
        "virtual panel: holds a non-zero min-height while replacing list children",
        Number.parseFloat(minHeightDuringReplace) > 0,
      );
      assertEqual(
        "virtual panel: restores scroller scrollTop when replaceChildren clamps it",
        container.scrollTop,
        22,
      );
    } finally {
      windowHost.insertBefore = origInsertBefore;
      list.replaceChildren = origReplaceChildren;
      container.scrollTop = 66;
      internals.renderVirtualRows(true);
    }

    rows = container.querySelectorAll(".git-graph-row");
    assertTrue(
      "virtual panel: selection returns when its row remounts",
      rows[2].classList.contains("selected"),
    );
    assertTrue(
      "virtual panel: unmounted focus transfers to the scroller",
      document.activeElement === container,
    );
    assertEqual(
      "virtual panel: unmount cancels pending hover work",
      shownTooltips.length,
      tooltipCountBeforeUnmount,
    );
    assertTrue("virtual panel: unmount aborts in-flight hover detail", hoverAbortSignal.aborted);

    container.scrollTop = 0;
    internals.renderVirtualRows();
    rows = container.querySelectorAll(".git-graph-row");
    assertTrue(
      "virtual panel: logical focus returns when its row remounts",
      document.activeElement === rows[0],
    );
    container.clientHeight = undefined;
    container.scrollTop = 0;
  }

  // ── Panel states ───────────────────────────────────────────
  {
    const container = document.getElementById("tab-git");

    internals.setStateForTests({ ...internals.emptyState(), loading: true });
    internals.renderPanel();
    assertContains(
      "panel: first load draws skeleton rows",
      container.innerHTML,
      "git-history-skeleton",
    );
    assertNotContains(
      "panel: first load carries no visible loading text",
      container.textContent,
      "Loading",
    );
    assertNotContains("panel: first load uses no spinner", container.innerHTML, "spinner");

    internals.setStateForTests({ ...internals.emptyState(), failed: true });
    internals.renderPanel();
    assertContains("panel: failure state", container.innerHTML, "Could not read");

    internals.setStateForTests(internals.emptyState());
    internals.renderPanel();
    // A repository with no commits is not a failure and must not read
    // like one.
    assertContains("panel: empty repository", container.innerHTML, "No commits yet");
    assertNotContains("panel: empty is not an error", container.innerHTML, "Could not");
    assertEqual(
      "panel: empty offers refresh",
      container.querySelectorAll(".git-panel-refresh").length,
      1,
    );
  }

  // ── Rows render with graph, badges, and meta ───────────────
  {
    const container = document.getElementById("tab-git");
    internals.setStateForTests(internals.emptyState());
    appendTestPage(
      [
        commit(SHA_A, [SHA_B], "tip commit", [
          { id: "refs/heads/main", name: "main", kind: "branch", is_head: true },
        ]),
        commit(SHA_B, [], "root commit"),
        commit(SHA_F, [], "tooltip-only commit"),
      ],
      null,
    );
    internals.renderPanel();

    const rows = container.querySelectorAll(".git-graph-row");
    assertEqual("rows: one per commit", rows.length, 3);
    assertEqual("rows: revision on the element", rows[0].dataset.revision, SHA_A);
    assertTrue(
      "rows: gutter holds an svg",
      rows[0].querySelectorAll(".git-graph-gutter").length === 1,
    );
    assertContains("rows: subject rendered", rows[0].innerHTML, "tip commit");
    assertContains("rows: badge rendered", rows[0].innerHTML, "main");
    // A row set is one Tab stop, not one stop per mounted commit.
    assertEqual("rows: first row is the roving anchor", rows[0].getAttribute("tabindex"), "0");
    assertEqual("rows: other rows leave the Tab order", rows[1].getAttribute("tabindex"), "-1");
    assertEqual("rows: exposed as buttons", rows[0].getAttribute("role"), "button");

    responses.set(`/api/git/commit/${SHA_A}`, {
      is_repo: true,
      commit: commit(SHA_A, [SHA_B], "first"),
      body: "verbose tooltip body",
      stats: { files_changed: 2, additions: 7, deletions: 3 },
      files: [],
      files_truncated: false,
    });
    shownTooltips.length = 0;
    const hidesBefore = tooltipHideCount;
    rows[0].focus();
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual("tooltip lifecycle: keyboard focus stays silent", shownTooltips.length, 0);

    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual("tooltip lifecycle: hover shows one anchored summary", shownTooltips.length, 1);
    assertTrue("tooltip lifecycle: row is the anchor", shownTooltips[0].anchor === rows[0]);
    assertContains(
      "tooltip lifecycle: rich summary reaches shared tooltip",
      shownTooltips[0].html,
      "git-commit-summary-compact",
    );

    const hidesBeforePointerLeave = tooltipHideCount;
    rows[0]._hovered = false;
    rows[0].dispatch("mouseleave");
    assertTrue(
      "tooltip lifecycle: pointer leave dismisses despite keyboard focus",
      tooltipHideCount > hidesBeforePointerLeave,
    );
    assertTrue(
      "tooltip lifecycle: pointer leave hides only the panel's own tooltip",
      hidWithinPanel(hidesBeforePointerLeave),
    );

    let resolveDelayedTooltip;
    responses.set(
      `/api/git/commit/${SHA_F}`,
      () =>
        new Promise((resolve) => {
          resolveDelayedTooltip = resolve;
        }),
    );
    rows[2]._hovered = true;
    rows[2].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    rows[2].focus();
    const tooltipCountBeforeKeyboardSelection = shownTooltips.length;
    const hidesBeforeKeyboardSelection = tooltipHideCount;
    rows[2].dispatch("keydown", keyboardEvent("Enter"));
    assertTrue(
      "tooltip lifecycle: keyboard selection dismisses immediately",
      tooltipHideCount > hidesBeforeKeyboardSelection,
    );
    assertTrue(
      "tooltip lifecycle: keyboard selection hides only the panel's own tooltip",
      hidWithinPanel(hidesBeforeKeyboardSelection),
    );
    resolveDelayedTooltip({
      is_repo: true,
      commit: commit(SHA_F, [], "tooltip-only commit"),
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 1 },
      files: [],
      files_truncated: false,
    });
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "tooltip lifecycle: stale pointer detail cannot reopen after keyboard selection",
      shownTooltips.length,
      tooltipCountBeforeKeyboardSelection,
    );
    rows[2]._hovered = false;
    assertTrue("tooltip lifecycle: dismissal remains observable", tooltipHideCount > hidesBefore);
    assertTrue(
      "tooltip lifecycle: every dismissal hides only the panel's own tooltip",
      hidWithinPanel(hidesBefore),
    );
  }

  // ── Selection and stale-response handling ──────────────────
  {
    responses.clear();
    responses.set(`/api/git/commit/${SHA_A}`, {
      is_repo: true,
      commit: commit(SHA_A, [], "first"),
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 0 },
      files: [{ path: "one.js", status: "modified", additions: 1, deletions: 0 }],
      files_truncated: false,
    });
    responses.set(`/api/git/commit/${SHA_B}`, {
      is_repo: true,
      commit: commit(SHA_B, [], "second"),
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 0 },
      files: [{ path: "two.js", status: "modified", additions: 1, deletions: 0 }],
      files_truncated: false,
    });

    const container = document.getElementById("tab-git");
    const rows = container.querySelectorAll(".git-graph-row");
    previewHtml = '<div class="git-commit-view">prior commit</div>';
    rows[0].dispatch("click");
    assertContains("selection: retains prior content while preparing", previewHtml, "prior commit");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertContains("selection: renders the clicked commit", previewHtml, "first");
    assertTrue("selection: row is marked", rows[0].classList.contains("selected"));
    // A commit is a selection like any other, so it owns the URL while
    // shown — replaced, not pushed, so skimming a history list does not
    // bury the reader's entry point.
    assertEqual(
      "selection: writes its own route",
      replacedRoutes[replacedRoutes.length - 1],
      `/commit/${SHA_A}`,
    );

    // Two selections in flight: the later one must win regardless of
    // which response lands first.
    const before = fetchCount;
    const canceledBefore = canceledDiffRevisions.length;
    rows[1].dispatch("click");
    assertEqual(
      "selection: cancels obsolete diff work while retaining its DOM",
      canceledDiffRevisions.slice(canceledBefore),
      [SHA_A],
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertContains("selection: switches to the newer commit", previewHtml, "second");
    assertTrue("selection: issued a request", fetchCount > before);

    // Re-selecting a cached commit must not ask for its detail again. Its body's Markdown,
    // which this stub never answers, is asked for again, as a failed request is.
    const detailRequests = () =>
      fetchRequests.filter((request) => request.url.startsWith("/api/git/commit/")).length;
    const cachedBefore = detailRequests();
    rows[0].dispatch("click");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertEqual("selection: cache avoids a refetch", detailRequests(), cachedBefore);

    // A shell navigation owns the preview after it happens. A late Git
    // response must not replace the newer file/navigation surface.
    let resolveDelayed;
    responses.set(
      `/api/git/commit/${SHA_D}`,
      () =>
        new Promise((resolve) => {
          resolveDelayed = resolve;
        }),
    );
    const delayedSelection = internals.selectCommit(SHA_D);
    await new Promise((resolve) => setTimeout(resolve, 0));
    const fileClaim = sandbox.MetabrowserShell.claimPreview("file");
    sandbox.MetabrowserShell.renderPreviewHtml("<div>file preview wins</div>", fileClaim);
    resolveDelayed({
      is_repo: true,
      commit: commit(SHA_D, [], "delayed commit"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    await delayedSelection;
    assertContains("selection: newer preview owner wins", previewHtml, "file preview wins");
    assertNotContains("selection: delayed commit is discarded", previewHtml, "delayed commit");
  }

  // ── Nav-like row keyboard contract ─────────────────────────
  {
    const container = document.getElementById("tab-git");
    internals.setStateForTests(internals.emptyState());
    appendTestPage(
      [commit(SHA_A, [SHA_B], "keyboard first"), commit(SHA_B, [], "keyboard second")],
      null,
    );
    internals.renderPanel();
    const rows = container.querySelectorAll(".git-graph-row");

    rows[0].focus();
    const down = keyboardEvent("ArrowDown");
    rows[0].dispatch("keydown", down);
    assertTrue("keyboard: handled down prevents page scroll", down.defaultPrevented);
    assertTrue("keyboard: down focuses the next commit", document.activeElement === rows[1]);
    assertEqual(
      "keyboard: down opens the next commit",
      internals.stateForTests().selectedId,
      SHA_B,
    );
    assertEqual(
      "keyboard: input task leaves the prior Tab anchor untouched",
      rows[0].getAttribute("tabindex"),
      "0",
    );
    assertEqual(
      "keyboard: input task does not promote the destination Tab anchor",
      rows[1].getAttribute("tabindex"),
      "-1",
    );
    // Focus and selection move in the input task; the focus-order write waits
    // for the selected view boundary so a retained diff cannot delay feedback.
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertEqual("keyboard: prior row leaves the Tab order", rows[0].getAttribute("tabindex"), "-1");
    assertEqual("keyboard: destination becomes the anchor", rows[1].getAttribute("tabindex"), "0");
    assertEqual("keyboard: destination scrolls into view", rows[1].scrollCalls, [
      { block: "nearest" },
    ]);

    const routeCountAtEdge = replacedRoutes.length;
    const clamped = keyboardEvent("ArrowDown");
    rows[1].dispatch("keydown", clamped);
    assertTrue("keyboard: clamped down still prevents page scroll", clamped.defaultPrevented);
    assertTrue("keyboard: clamped down keeps focus", document.activeElement === rows[1]);
    assertEqual("keyboard: clamped edge does not reopen", replacedRoutes.length, routeCountAtEdge);

    const up = keyboardEvent("ArrowUp", { repeat: true });
    rows[1].dispatch("keydown", up);
    assertTrue("keyboard: repeated up is handled", up.defaultPrevented);
    assertTrue("keyboard: up focuses the prior commit", document.activeElement === rows[0]);
    assertEqual("keyboard: up opens the prior commit", internals.stateForTests().selectedId, SHA_A);

    const modified = keyboardEvent("ArrowDown", { altKey: true });
    rows[0].dispatch("keydown", modified);
    assertTrue("keyboard: modified arrow is ignored", !modified.defaultPrevented);
    assertTrue("keyboard: ignored arrow leaves focus alone", document.activeElement === rows[0]);
    await new Promise((resolve) => setTimeout(resolve, 0));

    // J and K are Down and Up here as in the file tree, under the arrows' guards,
    // and dismiss a pending pointer-owned tooltip before moving, as the arrows do.
    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    const hidesBeforeJ = tooltipHideCount;
    const j = keyboardEvent("j", { repeat: true });
    rows[0].dispatch("keydown", j);
    rows[0]._hovered = false;
    assertTrue("keyboard: j dismisses the hover tooltip", tooltipHideCount > hidesBeforeJ);
    assertTrue("keyboard: j hides only the panel's own tooltip", hidWithinPanel(hidesBeforeJ));
    assertTrue("keyboard: repeated j is handled", j.defaultPrevented);
    assertTrue("keyboard: j focuses the next commit", document.activeElement === rows[1]);
    assertEqual("keyboard: j opens the next commit", internals.stateForTests().selectedId, SHA_B);
    await new Promise((resolve) => setTimeout(resolve, 0));

    const k = keyboardEvent("k");
    rows[1].dispatch("keydown", k);
    assertTrue("keyboard: k is handled", k.defaultPrevented);
    assertTrue("keyboard: k focuses the prior commit", document.activeElement === rows[0]);
    assertEqual("keyboard: k opens the prior commit", internals.stateForTests().selectedId, SHA_A);
    await new Promise((resolve) => setTimeout(resolve, 0));

    // Letters match in either case, as the shortcut registry matches them, so
    // Caps Lock does not turn the aliases off.
    const capsLock = keyboardEvent("J");
    rows[0].dispatch("keydown", capsLock);
    assertTrue("keyboard: an unshifted capital J is handled", capsLock.defaultPrevented);
    assertTrue("keyboard: capital J focuses the next commit", document.activeElement === rows[1]);
    assertEqual(
      "keyboard: capital J opens the next commit",
      internals.stateForTests().selectedId,
      SHA_B,
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    for (const modifier of ["altKey", "ctrlKey", "metaKey"]) {
      for (const key of ["j", "k"]) {
        const chord = keyboardEvent(key, { [modifier]: true });
        rows[1].dispatch("keydown", chord);
        assertTrue(`keyboard: ${modifier} with ${key} is ignored`, !chord.defaultPrevented);
      }
    }
    assertTrue("keyboard: ignored chords leave focus alone", document.activeElement === rows[1]);
    assertEqual(
      "keyboard: ignored chords leave the selection alone",
      internals.stateForTests().selectedId,
      SHA_B,
    );

    // Shift never changes a row key: Shift with K, J, or an arrow moves and
    // opens, as without it.
    for (const [key, from, to, revision] of [
      ["K", 1, 0, SHA_A],
      ["J", 0, 1, SHA_B],
      ["ArrowUp", 1, 0, SHA_A],
      ["ArrowDown", 0, 1, SHA_B],
    ]) {
      const shifted = keyboardEvent(key, { shiftKey: true });
      rows[from].dispatch("keydown", shifted);
      assertTrue(`keyboard: Shift with ${key} is handled`, shifted.defaultPrevented);
      assertTrue(`keyboard: Shift with ${key} moves focus`, document.activeElement === rows[to]);
      assertEqual(
        `keyboard: Shift with ${key} opens the commit`,
        internals.stateForTests().selectedId,
        revision,
      );
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    // With Commits already in front and no landing waiting, the Commits tab's key, `H`, only
    // moves focus, back to the row the reader left. A switch to Commits lands on the newest
    // row instead ("The Commits key lands on the newest row", below).
    document.activeElement = null;
    assertTrue("focusRow: the roving row takes focus", internals.focusCommitRow());
    assertTrue(
      "focusRow: in front, focus lands on the row left",
      document.activeElement === rows[1],
    );
  }

  // ── Preparation overlaps and reuses pointer intent ─────────
  {
    internals.setStateForTests(internals.emptyState());
    responses.clear();
    // This block counts preparation requests, so it starts with no comparison kept from
    // the commits earlier blocks opened.
    internals.clearComparisonCache();
    const container = document.getElementById("tab-git");
    appendTestPage(
      [commit(SHA_E, [], "prepared first"), commit(SHA_B, [], "prepared second")],
      "prepared-next",
    );
    appendTestPage([commit(SHA_C, [], "prepared third")], null);
    internals.renderPanel();
    const rows = container.querySelectorAll(".git-graph-row");
    let resolveDetail;
    let resolveComparison;
    responses.set(
      `/api/git/commit/${SHA_E}`,
      () =>
        new Promise((resolve) => {
          resolveDetail = resolve;
        }),
    );
    comparisonResponder = () =>
      new Promise((resolve) => {
        resolveComparison = resolve;
      });
    const comparisonsBefore = comparisonFetches.length;
    const detailsBefore = fetchCount;
    const previewPane =
      document.getElementById("preview-pane") ??
      document.register("preview-pane", document.createElement("div"));
    const priorCommit = document.createElement("div");
    priorCommit.className = "git-commit-view";
    priorCommit.textContent = "prior staged commit";
    previewPane.replaceChildren(priorCommit);
    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    assertEqual(
      "prepare: entering a row does not start comparison work before stable intent",
      comparisonFetches.length,
      comparisonsBefore,
    );
    assertEqual(
      "prepare: entering a row does not start detail work before stable intent",
      fetchCount,
      detailsBefore,
    );
    rows[0]._hovered = false;
    rows[0].dispatch("mouseleave");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "prepare: scrolling past a row starts no comparison work",
      comparisonFetches.length,
      comparisonsBefore,
    );
    assertEqual("prepare: scrolling past a row starts no detail work", fetchCount, detailsBefore);

    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "prepare: pointer intent starts one comparison",
      comparisonFetches.length,
      comparisonsBefore + 1,
    );

    const select = internals.selectCommit(SHA_E);
    await Promise.resolve();
    assertEqual(
      "pending: retained preview is aria-busy",
      previewPane.getAttribute("aria-busy"),
      "true",
    );
    assertTrue(
      "pending: retained preview uses the shared pending class",
      previewPane.classList.contains("preview-navigation-pending"),
    );
    assertContains(
      "pending: old commit remains mounted",
      previewPane.textContent,
      "prior staged commit",
    );
    assertEqual(
      "prepare: selection reuses pointer comparison",
      comparisonFetches.length,
      comparisonsBefore + 1,
    );
    assertEqual(
      "prepare: selection joins the pointer detail request",
      fetchCount,
      detailsBefore + 1,
    );
    resolveDetail({
      is_repo: true,
      commit: commit(SHA_E, [], "prepared first"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    resolveComparison({ comparison_id: SHA_E });
    await select;
    assertContains("prepare: selected commit is eventually shown", previewHtml, "prepared first");
    assertEqual(
      "pending: aria-busy clears after the swap",
      previewPane.getAttribute("aria-busy"),
      null,
    );
    assertTrue(
      "pending: class clears after the swap",
      !previewPane.classList.contains("preview-navigation-pending"),
    );

    comparisonResponder = async (revision) => ({ comparison_id: revision });
    const selectedComparisons = comparisonFetches.length;
    const selectedDetails = fetchCount;
    const selectedTooltips = shownTooltips.length;
    rows[0]._hovered = false;
    rows[0].dispatch("mouseleave");
    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "prepare: re-entering the current selected row does not refetch its comparison",
      comparisonFetches.length,
      selectedComparisons,
    );
    assertEqual("prepare: selected-row tooltip reuses detail", fetchCount, selectedDetails);
    assertEqual(
      "prepare: selected-row tooltip still opens",
      shownTooltips.length,
      selectedTooltips + 1,
    );

    for (const [revision, subject] of [
      [SHA_B, "prepared second"],
      [SHA_C, "prepared third"],
    ]) {
      responses.set(`/api/git/commit/${revision}`, {
        is_repo: true,
        commit: commit(revision, [], subject),
        body: "",
        stats: { files_changed: 0, additions: 0, deletions: 0 },
        files: [],
        files_truncated: false,
      });
    }
    const slotBefore = comparisonFetches.length;
    rows[0]._hovered = false;
    rows[1]._hovered = true;
    rows[1].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "prepare: a different row can still prepare after selected-row hover",
      comparisonFetches.length,
      slotBefore + 1,
    );
    const firstSignal = comparisonFetches[slotBefore].signal;
    rows[1]._hovered = false;
    rows[2]._hovered = true;
    rows[2].dispatch("mouseenter");
    assertTrue("prepare: newer pointer intent aborts the old slot", firstSignal.aborted);
    assertEqual(
      "prepare: replacement waits for stable intent",
      comparisonFetches.length,
      slotBefore + 1,
    );
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertEqual(
      "prepare: one replacement request serves the newer intent",
      comparisonFetches.length,
      slotBefore + 2,
    );
    rows[2]._hovered = false;
    rows[2].dispatch("mouseleave");

    // A file claiming the pane leaves selectedId intact, but its claim
    // invalidates the Git selection. Returning must prepare and reopen it,
    // and the comparison it prepares is the one kept for the commit ID.
    sandbox.MetabrowserShell.claimPreview("file");
    const reopenComparisons = comparisonFetches.length;
    const reopenMounts = renderedDiffRevisions.length;
    const reopenLabels = measuredLabels.length;
    rows[0]._hovered = true;
    rows[0].dispatch("mouseenter");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assertTrue(
      "prepare: another preview owner permits the same selected revision to prepare",
      measuredLabels.slice(reopenLabels).includes("gitRevision:comparisonData"),
    );
    assertEqual(
      "prepare: that preparation reads the kept comparison instead of asking again",
      comparisonFetches.length,
      reopenComparisons,
    );
    await internals.selectCommit(SHA_E);
    assertEqual(
      "prepare: reopening joins the preparation made after another owner",
      comparisonFetches.length,
      reopenComparisons,
    );
    assertEqual(
      "prepare: reopening mounts the selected revision",
      renderedDiffRevisions.length,
      reopenMounts + 1,
    );
    assertContains("prepare: reopening shows the same commit", previewHtml, "prepared first");
    rows[0]._hovered = false;
    rows[0].dispatch("mouseleave");
  }

  // Initial loading must not replace a connected stage or a ready commit while
  // the browser defers paint. Timers and frames advance independently.
  {
    const originalTimeout = sandbox.setTimeout;
    const originalClearTimeout = sandbox.clearTimeout;
    const originalAssets = sandbox.metabrowser.ensureKindAssets;
    const originalFreshness = sandbox.MetabrowserShell.sourceFreshness;
    const timers = new Map();
    const frames = [];
    let clock = 0;
    let nextTimer = 0;
    sandbox.setTimeout = (callback, delay) => {
      const id = ++nextTimer;
      timers.set(id, { callback, at: clock + delay });
      return id;
    };
    sandbox.clearTimeout = (id) => timers.delete(id);
    sandbox.requestAnimationFrame = (callback) => frames.push(callback);
    const advance = (milliseconds) => {
      clock += milliseconds;
      for (const [id, timer] of [...timers]) {
        if (timer.at <= clock && timers.delete(id)) {
          timer.callback();
        }
      }
    };
    const until = async (predicate, label) => {
      for (let turn = 0; turn < 100; turn += 1) {
        if (predicate()) {
          return;
        }
        await Promise.resolve();
      }
      throw new Error(`loading session did not reach ${label}`);
    };
    const pane = document.getElementById("preview-pane");
    const checkpoints = {};
    try {
      for (const boundary of ["paint", "assets"]) {
        const revision = (boundary === "paint" ? "21" : "22").repeat(20);
        responses.set(`/api/git/commit/${revision}`, {
          is_repo: true,
          commit: commit(revision, [], `ready before ${boundary}`),
          body: "",
          stats: { files_changed: 1, additions: 1, deletions: 0 },
          files: [{ path: "ready.js", status: "modified", additions: 1, deletions: 0 }],
          files_truncated: false,
        });
        let releaseAssets;
        const heldAssets = new Promise((resolve) => {
          releaseAssets = resolve;
        });
        sandbox.metabrowser.ensureKindAssets =
          boundary === "assets" ? () => heldAssets : originalAssets;
        pane.replaceChildren();
        const selecting = internals.selectCommit(revision);
        await until(
          () =>
            boundary === "paint"
              ? frames.length > 0
              : pane.querySelector(".git-commit-stage") !== null,
          boundary,
        );
        const stage = pane.querySelector(".git-commit-stage");
        advance(120);
        if (boundary === "paint") {
          const ready = pane.querySelector(".git-commit-stage");
          assertTrue("loading: paused paint retains the promoted commit", ready === stage);
          assertNotContains(
            "loading: paused paint never restores the spinner",
            previewHtml,
            "Loading commit",
          );
          checkpoints[boundary] = {
            readyConnected: stage.isConnected,
            loading: previewHtml.includes("Loading commit"),
          };
        } else {
          assertTrue(
            "loading: delayed spinner preserves the connected mount stage",
            stage.isConnected,
          );
          assertContains(
            "loading: slow initial assets still show the standard spinner",
            previewHtml,
            'class="spinner"',
          );
          checkpoints[boundary] = {
            stageConnected: stage.isConnected,
            spinner: previewHtml.includes('class="spinner"'),
          };
          releaseAssets();
          await until(() => frames.length > 0, "assets released");
        }
        assertEqual(
          "loading: busy state remains until paint",
          pane.getAttribute("aria-busy"),
          "true",
        );
        frames.shift()();
        frames.shift()();
        await selecting;
        assertContains(
          `loading: ${boundary} ends on the selected commit`,
          previewHtml,
          `ready before ${boundary}`,
        );
        assertEqual(
          `loading: ${boundary} mounts the selected diff`,
          renderedDiffRevisions.at(-1),
          revision,
        );
        assertTrue(
          `loading: ${boundary} mounted diff stays connected`,
          renderedDiffConnections.at(-1),
        );
        assertEqual(`loading: ${boundary} leaves no pending timer`, timers.size, 0);
        assertEqual("loading: paint clears busy state", pane.getAttribute("aria-busy"), null);
      }
      // An older paint callback must not finish the newer selection's busy state.
      const older = "23".repeat(20);
      const newer = "24".repeat(20);
      let releaseNewer;
      sandbox.metabrowser.ensureKindAssets = originalAssets;
      for (const revision of [older, newer]) {
        const detail = {
          is_repo: true,
          commit: commit(revision, [], revision === older ? "older ready" : "newer ready"),
          body: "",
          stats: { files_changed: 0, additions: 0, deletions: 0 },
          files: [],
          files_truncated: false,
        };
        responses.set(
          `/api/git/commit/${revision}`,
          revision === older
            ? detail
            : () =>
                new Promise((resolve) => {
                  releaseNewer = () => resolve(detail);
                }),
        );
      }
      const selectingOlder = internals.selectCommit(older);
      await until(() => frames.length > 0, "older paint");
      const selectingNewer = internals.selectCommit(newer);
      await until(() => releaseNewer !== undefined, "newer detail request");
      const newerClaim = pane.getAttribute("data-preview-pending-claim");
      frames.shift()();
      frames.shift()();
      await selectingOlder;
      assertEqual(
        "loading: older paint preserves newer busy state",
        pane.getAttribute("aria-busy"),
        "true",
      );
      assertEqual(
        "loading: older paint preserves newer claim",
        pane.getAttribute("data-preview-pending-claim"),
        newerClaim,
      );
      checkpoints.crossing = {
        newerBusyAfterOlderPaint: pane.getAttribute("aria-busy") === "true",
      };
      releaseNewer();
      await until(() => frames.length > 0, "newer paint");
      frames.shift()();
      frames.shift()();
      await selectingNewer;
      assertContains(
        "loading: crossing selections ends on newer commit",
        previewHtml,
        "newer ready",
      );
      assertEqual(
        "loading: newer paint clears its own busy state",
        pane.getAttribute("aria-busy"),
        null,
      );
      // A missing commit can wait for freshness assets after another selection starts.
      const missing = "27".repeat(20);
      const found = "28".repeat(20);
      let releaseFreshness;
      let releaseFound;
      sandbox.MetabrowserShell.sourceFreshness = () =>
        new Promise((resolve) => {
          releaseFreshness = resolve;
        });
      responses.set(`/api/git/commit/${missing}`, {
        httpStatus: 404,
        body: { error: "unknown revision", code: "commit_not_found" },
      });
      responses.set(
        `/api/git/commit/${found}`,
        () =>
          new Promise((resolve) => {
            releaseFound = resolve;
          }),
      );
      const selectingMissing = internals.selectCommit(missing);
      await until(() => releaseFreshness !== undefined, "missing commit freshness assets");
      const selectingFound = internals.selectCommit(found);
      await until(() => releaseFound !== undefined, "found commit detail");
      const foundClaim = pane.getAttribute("data-preview-pending-claim");
      releaseFreshness(null);
      await selectingMissing;
      assertEqual(
        "loading: missing completion preserves newer busy state",
        pane.getAttribute("aria-busy"),
        "true",
      );
      assertEqual(
        "loading: missing completion preserves newer claim",
        pane.getAttribute("data-preview-pending-claim"),
        foundClaim,
      );
      checkpoints.missing = { newerBusyAfterMissing: pane.getAttribute("aria-busy") === "true" };
      releaseFound({
        is_repo: true,
        commit: commit(found, [], "found after missing"),
        body: "",
        stats: { files_changed: 0, additions: 0, deletions: 0 },
        files: [],
        files_truncated: false,
      });
      await until(() => frames.length > 0, "found commit paint");
      frames.shift()();
      frames.shift()();
      await selectingFound;
      assertContains(
        "loading: missing crossing ends on newer commit",
        previewHtml,
        "found after missing",
      );
      assertEqual(
        "loading: found commit paint clears its busy state",
        pane.getAttribute("aria-busy"),
        null,
      );
      commitLoadingSession = checkpoints;
    } finally {
      sandbox.setTimeout = originalTimeout;
      sandbox.clearTimeout = originalClearTimeout;
      sandbox.metabrowser.ensureKindAssets = originalAssets;
      sandbox.MetabrowserShell.sourceFreshness = originalFreshness;
      delete sandbox.requestAnimationFrame;
    }
  }

  // The renderer must never start on a stage a newer pane owner removed.
  // Resolve each real preparation boundary in turn; selection and comparison
  // remain the production state machine, not a simulated cancellation result.
  {
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const originalAssets = sandbox.metabrowser.ensureKindAssets;
    const originalComparison = comparisonResponder;
    const originalView = sandbox.metabrowser.getRegisteredView;
    for (const [index, boundary] of ["assets", "comparison", "renderer"].entries()) {
      const revision = `${index + 10}`.repeat(20);
      responses.set(`/api/git/commit/${revision}`, {
        is_repo: true,
        commit: commit(revision, [], `staged ${boundary}`),
        body: "",
        stats: { files_changed: 1, additions: 1, deletions: 0 },
        files: [{ path: "stage.js", status: "modified", additions: 1, deletions: 0 }],
        files_truncated: false,
      });
      let release;
      const held = new Promise((resolve) => {
        release = resolve;
      });
      sandbox.metabrowser.ensureKindAssets =
        boundary === "assets"
          ? async () => {
              await held;
              diffAssetsLoaded = true;
            }
          : originalAssets;
      comparisonResponder =
        boundary === "comparison"
          ? async () => {
              await held;
              return { comparison_id: revision };
            }
          : async () => ({ comparison_id: revision });
      sandbox.metabrowser.getRegisteredView = (kind, view) => {
        const registered = originalView(kind, view);
        if (!registered || boundary !== "renderer") {
          return registered;
        }
        return {
          render: async (host, context) => {
            const handle = await registered.render(host, context);
            await held;
            return handle;
          },
        };
      };
      const pane = document.getElementById("preview-pane");
      const prior = document.createElement("div");
      prior.textContent = `prior useful ${boundary}`;
      pane.replaceChildren(prior);
      const rendersBefore = renderedDiffRevisions.length;
      const disposedBefore = disposedDiffRevisions.length;
      const selecting = internals.selectCommit(revision);
      await tick();
      assertTrue(`stage ${boundary}: prior useful content remains connected`, prior.isConnected);
      assertEqual(
        `stage ${boundary}: exactly one pending connected wrapper`,
        pane.querySelectorAll(".preview-file-stage").length,
        1,
      );
      assertEqual(
        `stage ${boundary}: render waits for selected preparation`,
        renderedDiffRevisions.length,
        rendersBefore + (boundary === "renderer" ? 1 : 0),
      );
      const fileClaim = sandbox.MetabrowserShell.claimPreview("file");
      assertEqual(
        `stage ${boundary}: another owner immediately removes staging`,
        pane.querySelectorAll(".preview-file-stage").length,
        0,
      );
      sandbox.MetabrowserShell.renderPreviewHtml(
        `<div>file wins over ${boundary}</div>`,
        fileClaim,
      );
      release();
      await selecting;
      assertContains(
        `stage ${boundary}: late work preserves file owner`,
        previewHtml,
        `file wins over ${boundary}`,
      );
      assertEqual(
        `stage ${boundary}: stale preparation never starts a renderer`,
        renderedDiffRevisions.length,
        rendersBefore + (boundary === "renderer" ? 1 : 0),
      );
      assertEqual(
        `stage ${boundary}: returned stale handle is disposed`,
        disposedDiffRevisions.length,
        disposedBefore + (boundary === "renderer" ? 1 : 0),
      );
      assertEqual(
        `stage ${boundary}: no staged wrapper leaks`,
        pane.querySelectorAll(".preview-file-stage").length,
        0,
      );
    }
    sandbox.metabrowser.ensureKindAssets = originalAssets;
    comparisonResponder = originalComparison;
    sandbox.metabrowser.getRegisteredView = originalView;
  }

  // Use the actual shell claim boundary and production hydration scheduler:
  // a file or Pulls owner must stop old Git work while retaining its DOM.
  {
    const originalClaim = sandbox.MetabrowserShell.claimPreview;
    const originalFetch = sandbox.metabrowser.fetchPluginData;
    const originalView = sandbox.metabrowser.getRegisteredView;
    const app = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/app.js"), "utf8");
    const actualClaim = app.match(
      /\nfunction claimPreview\(owner, selection\) \{[\s\S]*?\n\}/,
    )?.[0];
    assertTrue("cross-owner: actual shell claim function found", Boolean(actualClaim));
    sandbox.cancelPendingFilePreviewStage = () => {
      pendingStageCleanup?.();
    };
    sandbox.pullPageHost = null;
    sandbox.retainedPullPageDispose = null;
    sandbox.clearPreviewNavigationState = (pane) => {
      pane.classList.remove("preview-navigation-pending");
      pane.removeAttribute("aria-busy");
      pane.removeAttribute("data-preview-pending-claim");
    };
    sandbox.previewPane = {
      claim: () => {
        previewClaim += 1;
        return previewClaim;
      },
    };
    vm.runInContext(actualClaim, sandbox, { filename: "actual-app-claimPreview.js" });
    sandbox.MetabrowserShell.claimPreview = sandbox.claimPreview;
    const flush = async () => {
      for (let turn = 0; turn < 4; turn += 1) {
        await new Promise((resolve) => setImmediate(resolve));
      }
    };
    const revision = "90".repeat(20);
    const detail = (id) => ({
      is_repo: true,
      commit: commit(id, [], "cross-owner commit"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    responses.set(`/api/git/commit/${revision}`, detail(revision));
    let releaseComparison;
    const comparisonReleases = [];
    let staleSuccesses = 0;
    sandbox.metabrowser.fetchPluginData = (plugin, route, params, options) => {
      comparisonFetches.push({ plugin, route, params, signal: options?.signal });
      return new Promise((resolve, reject) => {
        const signal = options.signal;
        signal.addEventListener(
          "abort",
          () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
          { once: true },
        );
        releaseComparison = () => {
          if (!signal.aborted) {
            staleSuccesses += 1;
            resolve({ comparison_id: params.revision });
          }
        };
        comparisonReleases.push(releaseComparison);
      });
    };
    const selecting = internals.selectCommit(revision);
    await flush();
    const pendingSignal = comparisonFetches.at(-1).signal;
    const mountedBefore = renderedDiffRevisions.length;
    const comparisonsBeforeReopen = comparisonFetches.length;
    const releaseOldComparison = releaseComparison;
    sandbox.MetabrowserShell.claimPreview("file", { folder: false, path: "controlled.txt" });
    assertTrue("cross-owner: file claim aborts pending Git comparison", pendingSignal.aborted);
    assertEqual(
      "cross-owner: file claim retains Git selection",
      internals.stateForTests().selectedId,
      revision,
    );
    // Reopen synchronously before the old canceled selection's finally runs.
    // Its cleanup must not clear the new preparation for this same revision.
    const reopening = internals.selectCommit(revision);
    releaseOldComparison();
    await selecting;
    assertEqual("cross-owner: canceled comparison cannot succeed later", staleSuccesses, 0);
    assertEqual(
      "cross-owner: canceled comparison never starts renderer",
      renderedDiffRevisions.length,
      mountedBefore,
    );
    await flush();
    const rejoining = internals.selectCommit(revision);
    await flush();
    assertEqual(
      "cross-owner: old selection cleanup preserves the new same-revision slot",
      comparisonFetches.length,
      comparisonsBeforeReopen + 1,
    );
    for (const release of comparisonReleases) {
      release();
    }
    await Promise.all([reopening, rejoining]);
    sandbox.metabrowser.fetchPluginData = originalFetch;

    const { createHydrationScheduler } = await import(
      require("node:url").pathToFileURL(
        path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-view.js"),
      ).href
    );
    const requests = [],
      frames = [];
    let oldRenders = 0,
      cancelCalls = 0;
    const hydration = createHydrationScheduler({
      now: () => 0,
      load: (id, signal) =>
        new Promise((resolve, reject) => {
          requests.push({ id, signal, resolve });
          signal.addEventListener(
            "abort",
            () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
            { once: true },
          );
        }),
      render: () => {
        oldRenders += 1;
        return "painted";
      },
      fail: () => {},
      abandon: () => {},
      frame: (callback) => {
        frames.push(callback);
        return callback;
      },
      cancelFrame: (callback) => {
        const at = frames.indexOf(callback);
        if (at >= 0) {
          frames.splice(at, 1);
        }
      },
      after: () => {
        throw new Error("no jump timer expected");
      },
      cancelAfter: () => {},
    });
    sandbox.metabrowser.getRegisteredView = () => ({
      render: async () => ({
        cancelPending: () => {
          cancelCalls += 1;
          hydration.dispose();
        },
        dispose: () => hydration.dispose(),
      }),
    });
    const mountedRevision = "91".repeat(20);
    responses.set(`/api/git/commit/${mountedRevision}`, detail(mountedRevision));
    await internals.selectCommit(mountedRevision);
    // A comparison is kept in the task after the one that handed it to the diff.
    await new Promise((resolve) => setTimeout(resolve, 0));
    const retained = previewNode;
    const history = internals.stateForTests().pageCache;
    hydration.add("old-active", 0);
    hydration.add("old-queued", 1);
    hydration.setNearby([
      ["old-active", true],
      ["old-queued", true],
    ]);
    assertEqual("cross-owner: one active hydration and one queued", requests.length, 1);
    sandbox.MetabrowserShell.claimPreview("pull-request");
    assertEqual("cross-owner: Pulls claim cancels mounted Git work", cancelCalls, 1);
    assertTrue("cross-owner: active deferred request aborts", requests[0].signal.aborted);
    assertTrue("cross-owner: prior Git DOM stays connected", retained.isConnected);
    requests[0].resolve({});
    await flush();
    for (const frame of frames.splice(0)) {
      frame();
    }
    await flush();
    assertEqual("cross-owner: queued old request never starts", requests.length, 1);
    assertEqual("cross-owner: no old deferred answer renders", oldRenders, 0);
    assertTrue(
      "cross-owner: history pages retained",
      internals.stateForTests().pageCache === history,
    );
    assertEqual(
      "cross-owner: selected revision retained",
      internals.stateForTests().selectedId,
      mountedRevision,
    );
    sandbox.metabrowser.getRegisteredView = originalView;
    const comparisonsBefore = comparisonFetches.length;
    const mountsBefore = renderedDiffRevisions.length;
    await internals.selectCommit(mountedRevision);
    assertEqual(
      "cross-owner: returning same selected Git revision mounts its diff again",
      renderedDiffRevisions.length,
      mountsBefore + 1,
    );
    assertEqual(
      "cross-owner: the remount reads the comparison kept for the commit ID",
      comparisonFetches.length,
      comparisonsBefore,
    );
    assertContains(
      "cross-owner: returning Git renders its commit",
      previewHtml,
      "cross-owner commit",
    );
    assertEqual(
      "cross-owner: returning Git has no leaked stages",
      document.querySelectorAll(".preview-file-stage").length,
      0,
    );
    hydration.dispose();
    sandbox.MetabrowserShell.claimPreview = originalClaim;
  }

  // The commit diff another owner takes the pane from ends when that owner's content
  // replaces it, and its `L` with it. The shell's claim and install functions are lifted
  // from app.js; the registry and the plugin shortcut facade are production; the diff
  // stands in for diff-view.js, which attaches `L` on its layout chip and detaches it in
  // `dispose()` (tests/dom/diff-layout-fit-session.js pins that half).
  {
    const shell = sandbox.MetabrowserShell;
    const originals = {
      claimPreview: shell.claimPreview,
      renderPreviewHtml: shell.renderPreviewHtml,
      renderPreviewNode: shell.renderPreviewNode,
      view: sandbox.metabrowser.getRegisteredView,
    };
    const app = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/app.js"), "utf8");
    const lifted = [
      "claimPreview(owner, selection)",
      "finishRetainedPullPage()",
      "startPreviewAtTop()",
      "renderPreviewHtml(html, claim)",
      "renderPreviewNode(node, claim)",
    ].map((signature) => {
      const pattern = new RegExp(
        `\\nfunction ${signature.replace(/[()]/g, "\\$&")} \\{[\\s\\S]*?\\n\\}`,
      );
      const source = app.match(pattern)?.[0];
      assertTrue(`relinquished diff: app.js has ${signature}`, Boolean(source));
      return source ?? "";
    });
    sandbox.cancelPendingFilePreviewStage = () => pendingStageCleanup?.();
    sandbox.pullPageHost = null;
    sandbox.retainedPullPageDispose = null;
    sandbox.shellKeymap = null;
    sandbox.clearPreviewNavigationState = (pane) => {
      pane.classList.remove("preview-navigation-pending");
      pane.removeAttribute("aria-busy");
      pane.removeAttribute("data-preview-pending-claim");
    };
    sandbox.previewPane = {
      claim: () => {
        previewClaim += 1;
        return previewClaim;
      },
    };
    sandbox.isPreviewClaimCurrent = (claim) => claim === previewClaim;
    sandbox.disposeActivePluginViews = () => {};
    sandbox.stopFolderHeaderSubscription = () => {};
    sandbox.getSurfaceStore = () => null;
    sandbox.mountUnmanagedPreviewHost = (pane, content) => {
      if (typeof content === "string") {
        pane.innerHTML = content;
      } else {
        const host = document.createElement("div");
        host.className = "preview-surface-host";
        host.dataset.surfaceState = "active";
        host.appendChild(content);
        pane.replaceChildren(host);
        return host;
      }
      return pane;
    };
    sandbox.animatePreviewContentArrival = () => {};
    vm.runInContext(lifted.join("\n"), sandbox, { filename: "app.js (lifted)" });
    shell.claimPreview = sandbox.claimPreview;
    shell.renderPreviewHtml = sandbox.renderPreviewHtml;
    shell.renderPreviewNode = sandbox.renderPreviewNode;

    for (const name of ["keyboard-shortcuts.js", "plugin-shortcuts.js"]) {
      const filename = path.join(repoRoot, "src/metabrowser/static", name);
      vm.runInContext(fs.readFileSync(filename, "utf8"), sandbox, { filename });
    }
    const registry = sandbox.MetabrowserKeyboardShortcuts.create({ document });
    const facade = sandbox.MetabrowserPluginShortcuts;
    const detachRegistry = facade.attachShortcutRegistry(registry);
    /** What Help lists of the plugin keys: it lists a command with an attachment, live or not. */
    const helpKeys = () =>
      registry
        .snapshot("help", { includeInactive: true })
        .flatMap((group) => group.commands)
        .filter((command) => command.scope === "plugin")
        .map((command) => `${command.bindings.visible.join("")} ${command.copy.action}`);
    const mounts = [];
    sandbox.metabrowser.getRegisteredView = () => ({
      render: async (host, context) => {
        const root = document.createElement("div");
        const chip = document.createElement("button");
        root.appendChild(chip);
        host.appendChild(root);
        const layoutKey = facade.attachShortcut(chip, {
          activate: () => {},
          copy: {
            action: "Toggle diff layout",
            description: "Switch the diff between Split and Unified.",
            hint: "Layout",
          },
          group: "controls",
          id: "diff.layout",
          key: "l",
          order: 40,
        });
        const mount = { revision: context.revision, chip, canceled: 0, disposed: 0 };
        mounts.push(mount);
        return {
          cancelPending: () => {
            mount.canceled += 1;
          },
          dispose: () => {
            mount.disposed += 1;
            layoutKey.detach();
            root.remove();
          },
        };
      },
    });
    const revision = "92".repeat(20);
    responses.set(`/api/git/commit/${revision}`, {
      is_repo: true,
      commit: commit(revision, [], "relinquished commit"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });

    await internals.selectCommit(revision);
    const [first] = mounts;
    assertEqual("relinquished diff: the commit view mounts one diff", mounts.length, 1);
    assertEqual("relinquished diff: Help lists the diff's L", helpKeys(), ["L Toggle diff layout"]);

    shell.claimPreview("file", { folder: false, path: "after-commit.txt" });
    assertEqual("relinquished diff: a file claim cancels the diff's work", first.canceled, 1);
    assertEqual("relinquished diff: the diff waits for the file's content", first.disposed, 0);
    assertTrue("relinquished diff: the commit view stays on screen", first.chip.isConnected);
    assertEqual("relinquished diff: L stays while the diff is shown", helpKeys(), [
      "L Toggle diff layout",
    ]);
    // A second claim before the first one's content arrives keeps the one handoff.
    const fileClaim = shell.claimPreview("file", { folder: false, path: "later.txt" });
    assertEqual("relinquished diff: a second claim keeps the handoff", first.disposed, 0);

    shell.renderPreviewHtml('<div class="file-view">later.txt</div>', fileClaim);
    assertEqual("relinquished diff: the file's content disposes the diff", first.disposed, 1);
    assertEqual("relinquished diff: Help no longer lists L", helpKeys(), []);
    assertEqual(
      "relinquished diff: the chip keeps no aria-keyshortcuts",
      first.chip.getAttribute("aria-keyshortcuts"),
      null,
    );

    await internals.selectCommit(revision);
    const second = mounts[1];
    assertEqual("relinquished diff: showing the commit again mounts a diff", mounts.length, 2);
    assertEqual("relinquished diff: the earlier diff is disposed once", first.disposed, 1);
    assertEqual("relinquished diff: the new diff stays mounted", second?.disposed, 0);
    assertEqual("relinquished diff: Help lists L again", helpKeys(), ["L Toggle diff layout"]);
    assertEqual(
      "relinquished diff: L is on the new diff's chip",
      second?.chip.getAttribute("aria-keyshortcuts"),
      "L",
    );

    // The commit view's own replacement still disposes the diff it replaces.
    const replacement = "93".repeat(20);
    responses.set(`/api/git/commit/${replacement}`, {
      is_repo: true,
      commit: commit(replacement, [], "replacing commit"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    await internals.selectCommit(replacement);
    assertEqual("relinquished diff: the next commit disposes the shown diff", second?.disposed, 1);
    assertEqual("relinquished diff: one L for the shown commit", helpKeys(), [
      "L Toggle diff layout",
    ]);

    detachRegistry();
    registry.dispose();
    Object.assign(shell, {
      claimPreview: originals.claimPreview,
      renderPreviewHtml: originals.renderPreviewHtml,
      renderPreviewNode: originals.renderPreviewNode,
    });
    sandbox.metabrowser.getRegisteredView = originals.view;
    sandbox.retainedPullPageDispose = null;
  }

  // ── Changed files navigate through the shell ───────────────
  {
    openedPaths.length = 0;
    const preview = new FakeElement("div", document);
    const row = new FakeElement("button", document);
    row.classList.add("git-commit-file");
    row.dataset.path = "one.js";
    preview.appendChild(row);
    internals.wireCommitFileNavigation(preview);
    row.dispatch("click");
    assertEqual("navigation: opens through the shell event", openedPaths, ["one.js"]);
  }
  internals.teardown();
  responses.clear();
  registeredPanel = null;
  // /api/git/repo answers is_repo:false, so nothing is registered, but
  // a later init can retry after that transient/negative result.
  const viewAssets = [];
  const assetWaits = [];
  sandbox.metabrowser.ensureAsset = (name) => {
    viewAssets.push(name);
    return new Promise((resolve, reject) => assetWaits.push({ resolve, reject }));
  };
  // Discovery's retries, held here so the test fires them rather than waiting them out.
  const discoveryRetries = [];
  let nextRetryId = 0;
  const realSetTimeout = sandbox.setTimeout;
  const realClearTimeout = sandbox.clearTimeout;
  sandbox.setTimeout = (callback, ms) => {
    nextRetryId += 1;
    discoveryRetries.push({ id: nextRetryId, callback, ms });
    return nextRetryId;
  };
  sandbox.clearTimeout = (id) => {
    const index = discoveryRetries.findIndex((retry) => retry.id === id);
    if (index >= 0) {
      discoveryRetries.splice(index, 1);
    }
  };
  const repositoryReads = () =>
    fetchRequests.filter(({ url }) => String(url).startsWith("/api/git/repo")).length;
  responses.set("/api/git/repo", { is_repo: false, reason: "not_a_repo" });
  await panel.init();
  assertEqual("gate: a plain folder never asks for view helpers", viewAssets, []);
  assertEqual("gate: no tab outside a repository", registeredPanel, null);
  assertEqual("gate: an answer that the root is no repository is final", discoveryRetries, []);

  // A gate that gets no answer is asked again, at a doubling interval, until one comes.
  // A page that gave up on its first refused or timed-out read never showed Commits.
  responses.set("/api/git/repo", { httpStatus: 503, body: { error: "unavailable" } });
  await panel.init();
  assertEqual("gate: a failed read registers nothing", registeredPanel, null);
  assertEqual(
    "gate: a failed read is asked again",
    discoveryRetries.map(({ ms }) => ms),
    [1000],
  );
  discoveryRetries.shift()?.callback();
  await new Promise(setImmediate);
  assertEqual(
    "gate: each failure in a row waits twice as long",
    discoveryRetries.map(({ ms }) => ms),
    [2000],
  );

  // A teardown while a retry waits cancels it, and a retry that fires anyway belongs to
  // a discovery the teardown retired: it asks nothing and registers nothing, though the
  // repository would now answer. The next failure starts the backoff over.
  {
    const waiting = discoveryRetries[0];
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: SHA_A, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    const readsBefore = repositoryReads();
    internals.teardown();
    assertEqual("teardown: a waiting discovery retry is cancelled", discoveryRetries, []);
    // Time passes: every timer still scheduled fires, and so does the one torn down.
    for (const retry of [...discoveryRetries.splice(0), waiting]) {
      retry?.callback();
    }
    await new Promise(setImmediate);
    assertEqual("teardown: a retired retry reads nothing", repositoryReads(), readsBefore);
    assertEqual("teardown: a retired retry registers nothing", registeredPanel, null);
    responses.set("/api/git/repo", { httpStatus: 503, body: { error: "unavailable" } });
    await panel.init();
    assertEqual(
      "teardown: the next failure starts the backoff over",
      discoveryRetries.map(({ ms }) => ms),
      [1000],
    );
  }

  responses.set("/api/git/repo", {
    is_repo: true,
    root: "",
    head: { ref: "refs/heads/main", revision: SHA_A, detached: false, unborn: false },
  });
  responses.set("/api/git/refs", { is_repo: true, refs: [] });
  discoveryRetries.shift()?.callback();
  await new Promise(setImmediate);
  sandbox.setTimeout = realSetTimeout;
  sandbox.clearTimeout = realClearTimeout;
  assertTrue("gate: the retry that gets an answer registers Commits", registeredPanel !== null);
  assertEqual("gate: an answer ends the retries", discoveryRetries, []);
  internals.teardown();
  registeredPanel = null;
  responses.set("/api/git/repo", { is_repo: false, reason: "not_a_repo" });

  responses.set("/api/git/repo", {
    is_repo: true,
    root: "",
    head: { ref: "refs/heads/main", revision: SHA_A, detached: false, unborn: false },
  });
  responses.set("/api/git/refs", { is_repo: true, refs: [] });
  await panel.init();
  assertTrue(
    "gate: a repository registers its real Git tab before helper loading",
    registeredPanel !== null,
  );
  assertTrue(
    "gate: the Commits tab hands its key's focus to the history",
    registeredPanel.focusRow === internals.focusCommitRow,
  );
  assertEqual("gate: an unopened Git tab does not load the view helpers", viewAssets, []);
  registeredPanel.onShow();
  await new Promise(setImmediate);
  assertEqual("gate: opening Git requests the one helper bundle", viewAssets, ["sdk-views"]);
  assertTrue(
    "gate: pending helper shows history loading",
    document.getElementById("tab-git").querySelector(".git-history-skeleton") !== null,
  );
  assetWaits.shift().reject(new Error("view helpers unavailable"));
  await new Promise(setImmediate);
  assertTrue("gate: failed helpers retain the real Git tab", registeredPanel !== null);
  assertContains(
    "gate: helper failure has an actionable explanation",
    document.getElementById("tab-git").textContent,
    "Could not load Git view controls.",
  );
  const retry = document.getElementById("tab-git").querySelector(".git-panel-retry");
  assertTrue("gate: helper failure exposes a real retry button", retry !== null);
  retry.dispatch("click");
  await new Promise(setImmediate);
  assertEqual("gate: retry asks the same required bundle", viewAssets, ["sdk-views", "sdk-views"]);
  responses.set("/api/git/log", historyPage(0, [commit(SHA_A, [], "recovered history")], 1, SHA_A));
  assetWaits.shift().resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual("gate: visible retry restores real history", internals.stateForTests().rowCount, 1);
  assertNotContains(
    "gate: successful retry clears the helper failure",
    document.getElementById("tab-git").textContent,
    "Could not load Git view controls",
  );
  internals.teardown();
  await panel.init();
  registeredPanel.onShow();
  await new Promise(setImmediate);
  internals.teardown();
  await panel.init();
  const replacementPanel = registeredPanel;
  registeredPanel.onShow();
  await new Promise(setImmediate);
  assetWaits.shift().reject(new Error("abandoned helpers failed late"));
  await new Promise(setImmediate);
  assertTrue(
    "gate: abandoned failure cannot remove the replacement tab",
    registeredPanel === replacementPanel,
  );
  assertTrue(
    "gate: abandoned failure cannot replace newer loading state",
    document.getElementById("tab-git").querySelector(".git-history-skeleton") !== null,
  );
  assetWaits.shift().resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual(
    "gate: replacement completion restores history",
    internals.stateForTests().rowCount,
    1,
  );
  assertEqual("gate: helper retries preserve the one bundle identity", viewAssets, [
    "sdk-views",
    "sdk-views",
    "sdk-views",
    "sdk-views",
  ]);
  internals.teardown();
  await panel.init();
  registeredPanel.onShow();
  await new Promise(setImmediate);
  internals.teardown();
  await panel.init();
  const latestPanel = registeredPanel;
  registeredPanel.onShow();
  await new Promise(setImmediate);
  const beforeAbandonedSuccess = fetchCount;
  assetWaits.shift().resolve();
  await new Promise(setImmediate);
  assertTrue(
    "gate: abandoned success keeps the latest registration",
    registeredPanel === latestPanel,
  );
  assertEqual(
    "gate: abandoned success cannot start a history read",
    fetchCount,
    beforeAbandonedSuccess,
  );
  assertTrue(
    "gate: abandoned success cannot settle newer loading state",
    document.getElementById("tab-git").querySelector(".git-history-skeleton") !== null,
  );
  assetWaits.shift().resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual(
    "gate: latest helper owner alone restores history",
    internals.stateForTests().rowCount,
    1,
  );
  internals.teardown();
  const previousLocation = sandbox.location;
  const previousParseCommit = sandbox.MetabrowserNavigationRoute.parseCommit;
  sandbox.location = { pathname: `/commit/${SHA_A}` };
  sandbox.MetabrowserNavigationRoute.parseCommit = (pathname) =>
    pathname === `/commit/${SHA_A}` ? { revision: SHA_A } : null;
  responses.set(`/api/git/commit/${SHA_A}`, {
    is_repo: true,
    commit: commit(SHA_A, [], "recovered landing"),
    body: "",
    stats: { files_changed: 0, additions: 0, deletions: 0 },
    files: [],
    files_truncated: false,
  });
  const renderedBeforeLanding = renderedDiffRevisions.length;
  const landingInit = panel.init();
  await new Promise(setImmediate);
  assetWaits.shift().reject(new Error("landing helpers unavailable"));
  await landingInit;
  assertEqual(
    "gate: failed landing does not invoke unavailable view helpers",
    renderedDiffRevisions.length,
    renderedBeforeLanding,
  );
  document.getElementById("tab-git").querySelector(".git-panel-retry").dispatch("click");
  await new Promise(setImmediate);
  assetWaits.shift().resolve();
  for (
    let turn = 0;
    turn < 50 && renderedDiffRevisions.length === renderedBeforeLanding;
    turn += 1
  ) {
    await new Promise(setImmediate);
  }
  assertEqual(
    "gate: retry restores the addressed commit",
    renderedDiffRevisions.length,
    renderedBeforeLanding + 1,
  );
  assertEqual(
    "gate: recovered landing retains its route",
    sandbox.location.pathname,
    `/commit/${SHA_A}`,
  );
  assertEqual(
    "gate: recovered landing selects its exact commit",
    internals.stateForTests().selectedId,
    SHA_A,
  );
  sandbox.location = previousLocation;
  sandbox.MetabrowserNavigationRoute.parseCommit = previousParseCommit;
  sandbox.metabrowser.ensureAsset = async () => {};

  internals.setStateForTests(internals.emptyState());
  responses.delete("/api/git/log");
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertTrue("show: initial history failure is retained", internals.stateForTests().failed);

  const malformedInitialPage = historyPage(0, [commit(SHA_A, [], "missing checkpoint")], 1, SHA_A);
  delete malformedInitialPage.graph_checkpoint;
  responses.set("/api/git/log", malformedInitialPage);
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertTrue(
    "show: malformed initial history remains a visible failure",
    internals.stateForTests().failed,
  );
  assertContains(
    "show: malformed initial history offers recovery",
    document.getElementById("tab-git").textContent,
    "Could not read",
  );

  responses.set("/api/git/log", historyPage(0, [commit(SHA_A, [], "retry succeeded")], 1, SHA_A));
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual("show: reopening retries history", internals.stateForTests().rows.length, 1);
  assertTrue("show: successful retry clears failure", !internals.stateForTests().failed);

  // A rejected cursor invalidates append-only lane continuity. Reset to
  // the refresh state rather than retrying the same cursor on every show.
  internals.setStateForTests({
    ...internals.stateForTests(),
    cursor: "bad-cursor",
    endReached: false,
    failed: true,
  });
  responses.set("/api/git/log", { httpStatus: 400 });
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const rejectedCursor = internals.stateForTests();
  assertEqual("cursor: rejected cursor clears rows", rejectedCursor.rows.length, 0);
  assertEqual("cursor: rejected cursor is discarded", rejectedCursor.cursor, null);
  assertTrue("cursor: rejected cursor offers recovery", rejectedCursor.failed);
  assertEqual(
    "cursor: rejected cursor renders Retry",
    document.getElementById("tab-git").querySelectorAll(".git-panel-retry").length,
    1,
  );

  responses.set(
    "/api/git/log",
    historyPage(0, [commit(SHA_B, [], "cursor recovery succeeded")], 1, SHA_A),
  );
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual("cursor: reopening restarts at page one", internals.stateForTests().rows.length, 1);
  assertTrue("cursor: successful restart clears failure", !internals.stateForTests().failed);

  // ── Reopening after a checkout ─────────────────────────────
  //
  // HEAD is an input to lane layout, baked into each row when the page
  // was laid out, so a checkout made while another tab was showing can
  // only be recomputed, never repainted. Re-reading repository identity
  // on activation is what catches it.
  responses.set(`/api/git/commit/${SHA_B}`, {
    is_repo: true,
    commit: commit(SHA_B, [], "cursor recovery succeeded"),
    body: "",
    stats: { files_changed: 0, additions: 0, deletions: 0 },
    files: [],
    files_truncated: false,
  });
  await internals.selectCommit(SHA_B);
  assertTrue(
    "performance: selection records immediate feedback separately",
    measuredLabels.includes("gitRevision:selectionFeedback"),
  );
  assertTrue(
    "performance: selection retains the painted-ready total",
    measuredLabels.includes("gitRevision:selectToReady"),
  );
  const primedCache = fetchCount;
  await internals.selectCommit(SHA_B);
  assertEqual("head: the detail cache serves a repeat select", fetchCount, primedCache);

  responses.set("/api/git/repo", {
    is_repo: true,
    root: "",
    head: { ref: "refs/heads/other", revision: SHA_C, detached: false, unborn: false },
  });
  responses.set(
    "/api/git/log",
    historyPage(0, [commit(SHA_C, [], "after checkout"), commit(SHA_B, [], "older")], 2, SHA_C),
  );
  registeredPanel.onShow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assertEqual("head: a moved HEAD recomputes the graph", internals.stateForTests().rows.length, 2);
  assertEqual("head: state adopts the new revision", internals.stateForTests().headRevision, SHA_C);

  // A commit's object id is immutable but its payload is not: refs move
  // as branches and tags do, so a detail cached before the refresh must
  // not survive it.
  const afterRefresh = fetchCount;
  await internals.selectCommit(SHA_B);
  assertTrue("head: a refresh clears the detail cache", fetchCount > afterRefresh);

  // ── Switching to Commits lands on the newest commit ────────
  //
  // The neutral Commits entry selects the top row once history is here, an older selection
  // notwithstanding. The newest row is selected and is the list's Tab stop, focus stays on
  // the tab the switch left it on, a scrolled list comes back to its top, and a return
  // with history loaded asks only whether HEAD moved, never for history again.
  {
    responses.set(`/api/git/commit/${SHA_C}`, {
      is_repo: true,
      commit: commit(SHA_C, [], "after checkout"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    const container = document.getElementById("tab-git");
    const tab = document.createElement("button");
    tab.focus();
    container.scrollTop = 500;
    const requestsBefore = fetchRequests.length;
    neutralLanding = true;
    await panel.restoreCommitLanding();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const asked = fetchRequests.slice(requestsBefore).map((request) => request.url);
    assertEqual("newest: the top row is selected", internals.stateForTests().selectedId, SHA_C);
    assertEqual(
      "newest: its address replaces the entry",
      replacedRoutes.at(-1),
      `/commit/${SHA_C}`,
    );
    const newestRow = container.querySelector('.git-graph-row[data-ordinal="0"]');
    assertTrue("newest: the row is marked", newestRow?.classList.contains("selected") === true);
    assertEqual("newest: the row is the Tab stop", newestRow?.getAttribute("tabindex"), "0");
    assertTrue("newest: focus stays on the tab", document.activeElement === tab);
    assertEqual("newest: the list is back at its top", container.scrollTop, 0);
    assertEqual("newest: history is not asked for again", asked, [
      "/api/git/repo",
      `/api/git/commit/${SHA_C}`,
    ]);
    // An address that names a commit wins: the entry is not the neutral one.
    await internals.selectCommit(SHA_B);
    const landedBefore = replacedRoutes.length;
    await panel.restoreCommitLanding();
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertEqual(
      "newest: a non-neutral address selects nothing",
      replacedRoutes.length,
      landedBefore,
    );
    assertEqual("newest: the older commit stays", internals.stateForTests().selectedId, SHA_B);
  }

  // ── The Commits key lands on the newest row ──────────────
  //
  // The key switches to Commits and then asks the panel for its row (main-tabs.js), before
  // the landing has selected anything. That row is the newest, not the older one the reader
  // left: focused without scrolling the list and made its Tab stop, so `↓` opens the next
  // commit. A newest row the list has not mounted takes focus when the landing reveals it,
  // unless the reader has moved focus by then, and a refresh that replaces the focused row
  // gives focus back to the new one. A click on the tab leaves focus on the tab, and a
  // landing that lost the pane or the address steers nothing.
  {
    const container = document.getElementById("tab-git");
    const tab = document.register("commits-tab", document.createElement("button"));
    tab.className = "tab-btn";
    tab.dataset.tab = "git";
    const filesRow = document.register("files-row", document.createElement("div"));
    const filter = document.register("files-filter", document.createElement("input"));
    const rowAt = (ordinal) => container.querySelector(`.git-graph-row[data-ordinal="${ordinal}"]`);
    const settle = async () => {
      for (let tick = 0; tick < 50; tick += 1) {
        await new Promise((resolve) => setTimeout(resolve, 0));
      }
    };
    const detail = (revision) => ({
      is_repo: true,
      commit: commit(revision, [], "key detail"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    // What the key does from another tab (main-tabs.js bindShortcuts and openMainTab): it
    // gives up the pane, pushes the neutral entry, and asks the panel to land; the landing
    // shows the panel (activateNavPanel, below). Then it asks the panel for its row, or
    // focuses the tab while the panel has none.
    const pressCommitsDigit = () => {
      sandbox.MetabrowserShell.claimPreview("none");
      neutralLanding = true;
      const landing = panel.restoreCommitLanding();
      const took = registeredPanel.focusRow();
      if (!took) {
        tab.focus();
      }
      return { landing, took };
    };
    // A click on the tab: the button takes focus, and the switch is the key's, without the
    // request for a row.
    const clickCommitsTab = () => {
      tab.focus();
      sandbox.MetabrowserShell.claimPreview("none");
      neutralLanding = true;
      return panel.restoreCommitLanding();
    };
    // The key with Commits in front: openMainTab only shows the panel again, with no
    // landing of its own, and then asks for the row.
    const pressDigitWithCommitsShown = () => {
      registeredPanel.onShow();
      const took = registeredPanel.focusRow();
      if (!took) {
        tab.focus();
      }
      return took;
    };
    // Showing the panel from another tab puts its list at the top, and its onShow checks
    // history, which renders the rows at that top unless a page is on its way.
    const shellActivate = sandbox.MetabrowserShell.activateNavPanel;
    sandbox.MetabrowserShell.activateNavPanel = (id) => {
      if (id === "git") {
        container.scrollTop = 0;
        registeredPanel.onShow();
      }
    };
    // A held answer for the repository read that each landing and onShow make first.
    const holdRepo = (answer) => {
      let release = () => {};
      const held = new Promise((resolve) => (release = resolve));
      responses.set("/api/git/repo", async () => {
        await held;
        return answer;
      });
      return () => {
        release();
        responses.set("/api/git/repo", answer);
      };
    };
    const repoAt = (revision, ref = "refs/heads/main") => ({
      is_repo: true,
      root: "",
      head: { ref, revision, detached: false, unborn: false },
    });

    // Mounted: the reader left the older commit at ordinal 1 for Files.
    {
      filesRow.focus();
      const { landing, took } = pressCommitsDigit();
      const newest = rowAt(0);
      assertTrue(
        "H: the newest row takes focus at once",
        took && document.activeElement === newest,
      );
      assertEqual("H: focus does not scroll the list", newest?.focusCalls.at(-1), {
        preventScroll: true,
      });
      assertEqual("H: the newest row is the Tab stop", newest?.getAttribute("tabindex"), "0");
      assertEqual("H: the row left is not", rowAt(1)?.getAttribute("tabindex"), "-1");
      await landing;
      await settle();
      assertEqual("H: the newest is selected", internals.stateForTests().selectedId, SHA_C);
      assertTrue("H: focus stays on the newest row", document.activeElement === rowAt(0));
      assertEqual("H: it stays the Tab stop", rowAt(0)?.getAttribute("tabindex"), "0");
      assertEqual("H: the list stays at its top", container.scrollTop, 0);
      const down = keyboardEvent("ArrowDown");
      document.activeElement.dispatch("keydown", down);
      assertTrue("H: ↓ is handled", down.defaultPrevented);
      assertEqual("H: ↓ opens the next commit", internals.stateForTests().selectedId, SHA_B);
      assertTrue("H: ↓ focuses its row", document.activeElement === rowAt(1));
      await settle();
    }
    filesRow.focus();
    await clickCommitsTab();
    await settle();
    assertEqual("click: the newest is selected", internals.stateForTests().selectedId, SHA_C);
    assertEqual("click: the newest row is the Tab stop", rowAt(0)?.getAttribute("tabindex"), "0");
    assertTrue("click: focus stays on the tab", document.activeElement === tab);

    // HEAD moved while Commits was hidden. The landing's refresh replaces the rows, the
    // focused newest among them, and a browser then drops focus to the body; the landing
    // gives it to the new newest row.
    {
      filesRow.focus();
      responses.set(`/api/git/commit/${SHA_D}`, detail(SHA_D));
      responses.set("/api/git/repo", {
        is_repo: true,
        root: "",
        head: { ref: "refs/heads/other", revision: SHA_D, detached: false, unborn: false },
      });
      let releasePage = () => {};
      const pageHeld = new Promise((resolve) => (releasePage = resolve));
      let pageAsked = false;
      responses.set("/api/git/log", async () => {
        pageAsked = true;
        await pageHeld;
        return historyPage(
          0,
          [commit(SHA_D, [SHA_C], "moved head"), commit(SHA_C, [], "after checkout")],
          2,
          SHA_D,
        );
      });
      const { landing, took } = pressCommitsDigit();
      assertTrue(
        "H, refresh: the newest row takes focus",
        took && document.activeElement === rowAt(0),
      );
      for (let tick = 0; tick < 50 && !pageAsked; tick += 1) {
        await new Promise((resolve) => setTimeout(resolve, 0));
      }
      assertTrue("H, refresh: the refresh asks for history", pageAsked);
      assertEqual("H, refresh: the refresh replaced the rows", rowAt(0), null);
      // What a browser does when the focused element leaves the document.
      document.activeElement = null;
      releasePage();
      await landing;
      await settle();
      assertEqual(
        "H, refresh: the new newest is selected",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      assertTrue(
        "H, refresh: focus returns to the newest row",
        document.activeElement === rowAt(0),
      );
      assertEqual("H, refresh: without scrolling", rowAt(0)?.focusCalls.at(-1), {
        preventScroll: true,
      });
    }

    // The reader clicks text in the preview while the landing reads HEAD, which moved back:
    // focus goes nowhere before the refresh replaces the rows, and the landing leaves it
    // there. Only a row the refresh removed hands focus back.
    {
      filesRow.focus();
      responses.set(
        "/api/git/log",
        historyPage(
          0,
          [commit(SHA_C, [SHA_B], "checked out again"), commit(SHA_B, [], "older")],
          2,
          SHA_C,
        ),
      );
      const releaseRepo = holdRepo(repoAt(SHA_C));
      const { landing, took } = pressCommitsDigit();
      assertTrue(
        "H, text click: the newest row takes focus",
        took && document.activeElement === rowAt(0),
      );
      // A click on text no one can focus: the browser reports the body.
      document.activeElement = null;
      releaseRepo();
      await landing;
      await settle();
      assertEqual(
        "H, text click: the newest is selected",
        internals.stateForTests().selectedId,
        SHA_C,
      );
      assertTrue("H, text click: focus stays nowhere", document.activeElement === null);
    }

    // The reader scrolls the key's row away while the landing reads HEAD, which moved
    // again: focus parks on the scroller, and the refresh that replaces the rows forgets the
    // parking, so no render hands focus back. The landing gives it to the new newest row.
    {
      filesRow.focus();
      responses.set(
        "/api/git/log",
        historyPage(
          0,
          [commit(SHA_D, [SHA_C], "moved again"), commit(SHA_C, [], "before the move")],
          2,
          SHA_D,
        ),
      );
      const releaseRepo = holdRepo(repoAt(SHA_D));
      const { landing, took } = pressCommitsDigit();
      assertTrue(
        "H, parked refresh: the newest row takes focus",
        took && document.activeElement === rowAt(0),
      );
      // Where renderVirtualRows parks focus when the focused row leaves the window.
      container.focus();
      releaseRepo();
      await landing;
      await settle();
      assertEqual(
        "H, parked refresh: the new newest is selected",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      assertTrue(
        "H, parked refresh: focus returns to the newest row",
        document.activeElement === rowAt(0),
      );
    }

    // A page of the old walk settles while a click's landing reads HEAD, which moved. The
    // landing waits for the read, so the walk the refresh lays out answers it, not the old
    // one: the list and the pane both show the new newest commit.
    {
      const oldWalk = [
        commit(SHA_D, [SHA_C], "old newest"),
        commit(SHA_C, [SHA_B], "old second"),
        commit(SHA_B, [], "old third"),
      ];
      const old = internals.emptyState();
      old.headRevision = SHA_D;
      old.headRef = "refs/heads/main";
      internals.setStateForTests(old);
      const firstPage = historyPage(0, oldWalk.slice(0, 2), 3, SHA_D);
      internals.appendPage(oldWalk.slice(0, 2), firstPage.cursor, firstPage);
      internals.renderPanel();
      await settle();
      responses.set(`/api/git/commit/${SHA_D}`, detail(SHA_D));
      responses.set(`/api/git/commit/${SHA_E}`, detail(SHA_E));
      responses.set("/api/git/log", async (url) => {
        const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
        return cursor === "history:1"
          ? historyPage(1, oldWalk.slice(2), 3, SHA_D)
          : historyPage(
              0,
              [commit(SHA_E, [SHA_D], "moved during the read"), commit(SHA_D, [], "under it")],
              2,
              SHA_E,
            );
      });
      const releaseRepo = holdRepo(repoAt(SHA_E));
      filesRow.focus();
      // The landing selects the cached newest immediately without blocking on HEAD; when
      // the background HEAD check later reports that HEAD moved, the panel supersedes the
      // walk and lands on the new newest commit.
      const landing = clickCommitsTab();
      await settle();
      assertEqual(
        "read: the cached newest opens immediately",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      assertEqual(
        "read: the cached newest address lands before HEAD answers",
        replacedRoutes.at(-1),
        `/commit/${SHA_D}`,
      );
      // The reader scrolls, and the old walk's next page settles while HEAD is read.
      assertTrue("read: the old walk's next page loads", await internals.loadNextPage(false));
      await settle();
      releaseRepo();
      await landing;
      await settle();
      assertEqual("read: the new newest is selected", internals.stateForTests().selectedId, SHA_E);
      assertEqual(
        "read: its address replaces the entry",
        replacedRoutes.at(-1),
        `/commit/${SHA_E}`,
      );
      assertTrue(
        "read: the new newest row is marked",
        rowAt(0)?.classList.contains("selected") === true,
      );
      assertTrue("read: focus stays on the tab", document.activeElement === tab);
    }

    // HEAD did not move. The panel was showing and reading HEAD when the reader scrolled a
    // page into loading and clicked the tab: the landing skips its own read behind the page,
    // the page settles during the panel's read and leaves the landing to it, and the read
    // answers it as it ends.
    {
      const walk = [
        commit(SHA_D, [SHA_C], "still newest"),
        commit(SHA_C, [SHA_B], "still second"),
        commit(SHA_B, [], "still third"),
      ];
      const kept = internals.emptyState();
      kept.headRevision = SHA_D;
      kept.headRef = "refs/heads/main";
      internals.setStateForTests(kept);
      const firstPage = historyPage(0, walk.slice(0, 2), 3, SHA_D);
      internals.appendPage(walk.slice(0, 2), firstPage.cursor, firstPage);
      internals.renderPanel();
      await settle();
      let releasePage = () => {};
      const pageHeld = new Promise((resolve) => (releasePage = resolve));
      responses.set("/api/git/log", async () => {
        await pageHeld;
        return historyPage(1, walk.slice(2), 3, SHA_D);
      });
      const releaseRepo = holdRepo(repoAt(SHA_D));
      registeredPanel.onShow();
      await settle();
      const page = internals.loadNextPage(false);
      filesRow.focus();
      const routesBefore = replacedRoutes.length;
      const landing = clickCommitsTab();
      releasePage();
      assertTrue("unmoved: the next page loads", await page);
      await landing;
      await settle();
      assertTrue(
        "unmoved: the landing opens the cached newest without waiting for HEAD",
        replacedRoutes.length > routesBefore && replacedRoutes.at(-1) === `/commit/${SHA_D}`,
      );
      releaseRepo();
      await settle();
      assertEqual(
        "unmoved: the cached newest stays selected after HEAD confirms",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      assertEqual(
        "unmoved: its address replaces the entry",
        replacedRoutes.at(-1),
        `/commit/${SHA_D}`,
      );
    }

    // As above, but the panel's read gets no answer. No answer is no news that HEAD moved,
    // so the walk the panel holds answers the landing as the read ends, and it does not
    // wait for the next time the panel shows.
    {
      const walk = [
        commit(SHA_D, [SHA_C], "unconfirmed newest"),
        commit(SHA_C, [SHA_B], "unconfirmed second"),
        commit(SHA_B, [], "unconfirmed third"),
      ];
      const kept = internals.emptyState();
      kept.headRevision = SHA_D;
      kept.headRef = "refs/heads/main";
      internals.setStateForTests(kept);
      const firstPage = historyPage(0, walk.slice(0, 2), 3, SHA_D);
      internals.appendPage(walk.slice(0, 2), firstPage.cursor, firstPage);
      internals.renderPanel();
      await settle();
      let releasePage = () => {};
      const pageHeld = new Promise((resolve) => (releasePage = resolve));
      responses.set("/api/git/log", async () => {
        await pageHeld;
        return historyPage(1, walk.slice(2), 3, SHA_D);
      });
      const releaseRepo = holdRepo({ httpStatus: 503, body: { error: "unavailable" } });
      registeredPanel.onShow();
      await settle();
      const page = internals.loadNextPage(false);
      filesRow.focus();
      const routesBefore = replacedRoutes.length;
      const removedBefore = removedPanels.length;
      const landing = clickCommitsTab();
      releasePage();
      assertTrue("no answer: the next page loads", await page);
      await landing;
      await settle();
      assertTrue(
        "no answer: the landing opens the cached newest without waiting for HEAD",
        replacedRoutes.length > routesBefore && replacedRoutes.at(-1) === `/commit/${SHA_D}`,
      );
      releaseRepo();
      await settle();
      assertEqual(
        "no answer: the walk keeps the newest selected",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      // The case before left the same address last, so only the routes this one added count.
      const added = replacedRoutes.slice(routesBefore);
      assertTrue(
        "no answer: its address replaces the entry",
        added.length > 0 && added.every((route) => route === `/commit/${SHA_D}`),
      );
      // The shell stub records a removed tab and keeps the registration, so the record is
      // what tells.
      assertEqual("no answer: the panel keeps its tab", removedPanels.length, removedBefore);
      responses.set("/api/git/repo", repoAt(SHA_D));
    }

    // As above, but the page answers that the history session expired, and recovery rebuilds
    // the walk while the panel's read is still on its way. Recovery read HEAD itself, so the
    // rebuilt walk answers the landing at once, and the older read, whose answer is for a
    // walk that is gone, holds nothing and changes nothing when it ends.
    {
      const walk = [
        commit(SHA_D, [SHA_C], "rebuilt newest"),
        commit(SHA_C, [SHA_B], "rebuilt second"),
        commit(SHA_B, [], "rebuilt third"),
      ];
      const expiring = internals.emptyState();
      expiring.headRevision = SHA_D;
      expiring.headRef = "refs/heads/main";
      internals.setStateForTests(expiring);
      const firstPage = historyPage(0, walk.slice(0, 2), 3, SHA_D);
      internals.appendPage(walk.slice(0, 2), firstPage.cursor, firstPage);
      internals.renderPanel();
      await settle();
      let releasePage = () => {};
      const pageHeld = new Promise((resolve) => (releasePage = resolve));
      responses.set("/api/git/log", async (url) => {
        const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
        if (cursor === "history:1") {
          await pageHeld;
          return { httpStatus: 410 };
        }
        return historyPage(0, walk.slice(0, 2), 3, SHA_D);
      });
      // Only the panel's read waits; recovery's own read answers at once.
      let releaseRead = () => {};
      const readHeld = new Promise((resolve) => (releaseRead = resolve));
      let reads = 0;
      responses.set("/api/git/repo", async () => {
        reads += 1;
        if (reads === 1) {
          await readHeld;
        }
        return repoAt(SHA_D);
      });
      registeredPanel.onShow();
      await settle();
      const page = internals.loadNextPage(false);
      filesRow.focus();
      const routesBefore = replacedRoutes.length;
      const landing = clickCommitsTab();
      releasePage();
      await page;
      await landing;
      await settle();
      assertEqual("expired: recovery read HEAD again", reads, 2);
      assertEqual(
        "expired: the rebuilt walk answers the landing",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      const answered = replacedRoutes.length;
      assertTrue(
        "expired: its address replaces the entry",
        answered > routesBefore &&
          replacedRoutes.slice(routesBefore).every((route) => route === `/commit/${SHA_D}`),
      );
      releaseRead();
      await settle();
      assertEqual("expired: the older read changes nothing", replacedRoutes.length, answered);
      assertEqual(
        "expired: the newest stays selected",
        internals.stateForTests().selectedId,
        SHA_D,
      );
      responses.set("/api/git/repo", repoAt(SHA_D));
    }

    // HEAD moved, and the reader scrolled a page of the old walk into loading while HEAD was
    // read. The page is still on its way when the read ends: it is obsolete with its walk,
    // so the refresh replaces the walk anyway, and the landing selects the new newest commit.
    {
      const oldWalk = [
        commit(SHA_D, [SHA_C], "before the move"),
        commit(SHA_C, [SHA_B], "second before"),
        commit(SHA_B, [], "third before"),
      ];
      const old = internals.emptyState();
      old.headRevision = SHA_D;
      old.headRef = "refs/heads/main";
      internals.setStateForTests(old);
      const firstPage = historyPage(0, oldWalk.slice(0, 2), 3, SHA_D);
      internals.appendPage(oldWalk.slice(0, 2), firstPage.cursor, firstPage);
      internals.renderPanel();
      await settle();
      let releasePage = () => {};
      const pageHeld = new Promise((resolve) => (releasePage = resolve));
      responses.set("/api/git/log", async (url) => {
        const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
        if (cursor === "history:1") {
          await pageHeld;
          return historyPage(1, oldWalk.slice(2), 3, SHA_D);
        }
        return historyPage(
          0,
          [commit(SHA_E, [SHA_D], "after the move"), commit(SHA_D, [], "under it")],
          2,
          SHA_E,
        );
      });
      const releaseRepo = holdRepo(repoAt(SHA_E));
      filesRow.focus();
      const routesBefore = replacedRoutes.length;
      const landing = clickCommitsTab();
      await settle();
      const page = internals.loadNextPage(false);
      releaseRepo();
      await landing;
      await settle();
      assertEqual(
        "moved, page loading: the new newest is selected",
        internals.stateForTests().selectedId,
        SHA_E,
      );
      assertTrue(
        "moved, page loading: the new newest address replaces the entry",
        replacedRoutes.length > routesBefore && replacedRoutes.at(-1) === `/commit/${SHA_E}`,
      );
      assertEqual(
        "moved, page loading: the walk is the new one",
        internals.stateForTests().headRevision,
        SHA_E,
      );
      releasePage();
      assertTrue("moved, page loading: the obsolete page lands nothing", !(await page));
      await settle();
      assertEqual(
        "moved, page loading: the newest stays selected",
        internals.stateForTests().selectedId,
        SHA_E,
      );
    }

    // Not mounted: the reader left a commit far down a history deep enough to evict its first
    // page. The tab holds focus while the landing replays that page, and the reveal hands it
    // to the newest row; the row left never takes it, so the list stays at its top.
    {
      const total = 8;
      const revisions = Array.from({ length: total }, (_value, index) =>
        (index + 8000).toString(16).padStart(40, "0"),
      );
      const walk = revisions.map((revision, index) =>
        commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `key commit ${index}`),
      );
      responses.set("/api/git/repo", {
        is_repo: true,
        root: "",
        head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
      });
      let holdFirstPage = null;
      let firstPageAsked = false;
      responses.set("/api/git/log", async (url) => {
        const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
        const page = Number(cursor?.split(":")[1] ?? 0);
        if (page === 0) {
          firstPageAsked = true;
          await holdFirstPage;
        }
        return historyPage(page, walk.slice(page * 2, page * 2 + 2), total, revisions[0]);
      });
      for (const revision of revisions) {
        responses.set(`/api/git/commit/${revision}`, detail(revision));
      }
      const deep = internals.emptyState();
      deep.headRevision = revisions[0];
      deep.headRef = "refs/heads/main";
      internals.setStateForTests(deep);
      for (let page = 0; page < 4; page += 1) {
        const pageCommits = walk.slice(page * 2, page * 2 + 2);
        const wire = historyPage(page, pageCommits, total, revisions[0]);
        internals.appendPage(pageCommits, wire.cursor, wire);
      }
      container.clientHeight = 44;
      // The reader scrolls down to an older commit, selects it, and leaves for Files.
      const leaveFromFarDown = async () => {
        container.scrollTop = 132;
        internals.renderPanel();
        await settle();
        await internals.selectCommit(revisions[6]);
        filesRow.focus();
      };

      await leaveFromFarDown();
      const left = rowAt(6);
      assertEqual(
        "H, unmounted: the row left is the Tab stop",
        left?.getAttribute("tabindex"),
        "0",
      );
      assertEqual("H, unmounted: the newest row is not mounted", rowAt(0), null);
      const { landing, took } = pressCommitsDigit();
      assertTrue("H, unmounted: no row takes focus yet", !took);
      assertTrue("H, unmounted: the tab holds focus", document.activeElement === tab);
      assertEqual("H, unmounted: the row left is not focused", left?.focusCalls, []);
      await landing;
      await settle();
      const newest = rowAt(0);
      assertEqual(
        "H, unmounted: the newest is selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue(
        "H, unmounted: the newest row takes focus once revealed",
        newest !== null && document.activeElement === newest,
      );
      assertEqual("H, unmounted: without scrolling", newest?.focusCalls.at(-1), {
        preventScroll: true,
      });
      assertEqual("H, unmounted: the list stays at its top", container.scrollTop, 0);
      assertEqual(
        "H, unmounted: the newest row is the Tab stop",
        newest?.getAttribute("tabindex"),
        "0",
      );
      const down = keyboardEvent("ArrowDown");
      newest?.dispatch("keydown", down);
      assertEqual(
        "H, unmounted: ↓ opens the next commit",
        internals.stateForTests().selectedId,
        revisions[1],
      );
      assertTrue("H, unmounted: ↓ focuses its row", document.activeElement === rowAt(1));
      await settle();

      // The reader moves focus while the landing waits for the first page: it stays there.
      // Scrolling the focused row away parked focus on the scroller first, and that
      // suspension, stale once the reader left for Files, does not take focus back either.
      await leaveFromFarDown();
      let releaseFirstPage = () => {};
      holdFirstPage = new Promise((resolve) => (releaseFirstPage = resolve));
      firstPageAsked = false;
      const moved = pressCommitsDigit();
      assertTrue("H, moved: the tab holds focus", !moved.took && document.activeElement === tab);
      for (let tick = 0; tick < 50 && !firstPageAsked; tick += 1) {
        await new Promise((resolve) => setTimeout(resolve, 0));
      }
      assertTrue("H, moved: the landing waits for the first page", firstPageAsked);
      filter.focus();
      releaseFirstPage();
      await moved.landing;
      await settle();
      assertEqual(
        "H, moved: the newest is still selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue(
        "H, moved: focus stays where the reader put it",
        document.activeElement === filter,
      );

      // The reader clicks text while the tab holds focus: focus goes nowhere, and the landing
      // leaves it there; nowhere is not the tab.
      await leaveFromFarDown();
      const nowhere = pressCommitsDigit();
      assertTrue(
        "H, text click on the tab: the tab holds focus",
        !nowhere.took && document.activeElement === tab,
      );
      document.activeElement = null;
      await nowhere.landing;
      await settle();
      assertEqual(
        "H, text click on the tab: the newest is selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue("H, text click on the tab: focus stays nowhere", document.activeElement === null);

      // A click after focus last parked on the scroller: the reader focused a row, scrolled it
      // away, and left for Files. The landing's reveal mounts that row again, and it does not
      // take focus back from the tab.
      container.scrollTop = 0;
      internals.renderPanel();
      await settle();
      rowAt(1)?.focus();
      container.scrollTop = 132;
      internals.renderPanel();
      await settle();
      assertTrue(
        "click, parked: focus parks on the scroller",
        document.activeElement === container && internals.stateForTests().focusSuspended,
      );
      filesRow.focus();
      await clickCommitsTab();
      await settle();
      assertEqual(
        "click, parked: the newest is selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue("click, parked: the row left is mounted again", rowAt(1) !== null);
      assertTrue("click, parked: focus stays on the tab", document.activeElement === tab);

      // The key with Commits in front while a click's landing waits on HEAD. The reader
      // focused a row since and scrolled it away, so focus parked on the scroller; the
      // key's row is still the newest, and a render that mounts the row left at the top
      // gives it neither focus nor the Tab stop. Page reads wait too, so nothing settles
      // until both answers come.
      filesRow.focus();
      let releaseRepo = holdRepo(repoAt(revisions[0]));
      const pageLog = responses.get("/api/git/log");
      let releasePages = () => {};
      const pagesHeld = new Promise((resolve) => (releasePages = resolve));
      responses.set("/api/git/log", async (url) => {
        await pagesHeld;
        return pageLog(url);
      });
      const waiting = clickCommitsTab();
      rowAt(1)?.focus();
      container.scrollTop = 132;
      internals.renderPanel();
      assertTrue("in front: focus parks on the scroller", document.activeElement === container);
      assertTrue("in front: the newest row is not mounted", rowAt(0) === null);
      const rowTaken = pressDigitWithCommitsShown();
      assertTrue("in front: the tab holds focus", !rowTaken && document.activeElement === tab);
      container.scrollTop = 0;
      internals.renderPanel();
      assertTrue("in front: the row left is mounted again", rowAt(1) !== null);
      assertTrue("in front: it does not take focus", document.activeElement === tab);
      assertEqual(
        "in front: the newest row is the Tab stop",
        rowAt(0)?.getAttribute("tabindex"),
        "0",
      );
      responses.set("/api/git/log", pageLog);
      releasePages();
      releaseRepo();
      await waiting;
      await settle();
      assertEqual(
        "in front: the newest is selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue("in front: the newest row takes focus", document.activeElement === rowAt(0));

      // A landing that lost the pane steers nothing: a file takes it while the click's landing
      // waits, HEAD answers and the list renders, and the key with Commits in front then
      // hands focus to the row the reader left, as with no landing. That row is still the
      // Tab stop, and the landing selects nothing.
      await internals.selectCommit(revisions[1]);
      await settle();
      filesRow.focus();
      releaseRepo = holdRepo(repoAt(revisions[0]));
      const lost = clickCommitsTab();
      panel.cancelPending();
      sandbox.MetabrowserShell.claimPreview("file");
      neutralLanding = false;
      releaseRepo();
      await lost;
      await settle();
      assertEqual(
        "lost: the landing selects nothing",
        internals.stateForTests().selectedId,
        revisions[1],
      );
      assertEqual(
        "lost: the row left is still the Tab stop",
        rowAt(1)?.getAttribute("tabindex"),
        "0",
      );
      assertTrue("lost: a row takes focus", pressDigitWithCommitsShown());
      assertTrue("lost: it is the row the reader left", document.activeElement === rowAt(1));

      // Back during the key's wait: the address is no longer the neutral entry, and the
      // landing neither selects nor moves focus when HEAD answers.
      await leaveFromFarDown();
      releaseRepo = holdRepo(repoAt(revisions[0]));
      const back = pressCommitsDigit();
      assertTrue("back: the tab holds focus", !back.took && document.activeElement === tab);
      neutralLanding = false;
      await panel.restoreCommitLanding();
      releaseRepo();
      await back.landing;
      await settle();
      assertEqual(
        "back: the landing selects nothing",
        internals.stateForTests().selectedId,
        revisions[6],
      );
      assertTrue("back: focus stays on the tab", document.activeElement === tab);

      // A file takes the pane during the key's wait, and the reader moves to it: the
      // landing ends without selecting or moving focus.
      await leaveFromFarDown();
      releaseRepo = holdRepo(repoAt(revisions[0]));
      const file = pressCommitsDigit();
      panel.cancelPending();
      sandbox.MetabrowserShell.claimPreview("file");
      neutralLanding = false;
      filesRow.focus();
      releaseRepo();
      await file.landing;
      await settle();
      assertEqual(
        "file: the landing selects nothing",
        internals.stateForTests().selectedId,
        revisions[6],
      );
      assertTrue("file: focus stays with the file", document.activeElement === filesRow);
      delete container.clientHeight;
      container.scrollTop = 0;
    }

    // A page on its way when the key switches: onShow's history check waits for it and
    // renders nothing, so the window mounted further down is the last one drawn, though the
    // switch put the list at its top. The landing's reveal redraws it from the newest row,
    // which then takes focus.
    {
      const total = 4;
      const revisions = Array.from({ length: total }, (_value, index) =>
        (index + 9000).toString(16).padStart(40, "0"),
      );
      const walk = revisions.map((revision, index) =>
        commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `in flight ${index}`),
      );
      responses.set("/api/git/repo", repoAt(revisions[0]));
      for (const revision of revisions) {
        responses.set(`/api/git/commit/${revision}`, detail(revision));
      }
      const small = internals.emptyState();
      small.headRevision = revisions[0];
      small.headRef = "refs/heads/main";
      internals.setStateForTests(small);
      for (let page = 0; page < 2; page += 1) {
        const pageCommits = walk.slice(page * 2, page * 2 + 2);
        const wire = historyPage(page, pageCommits, total, revisions[0]);
        internals.appendPage(pageCommits, wire.cursor, wire);
      }
      container.clientHeight = 44;
      let windowFound = false;
      for (const top of [44, 55, 66, 77, 88]) {
        container.scrollTop = top;
        internals.renderPanel();
        await settle();
        if (rowAt(0) === null && rowAt(2) !== null) {
          windowFound = true;
          break;
        }
      }
      assertTrue("in flight: a window without the newest row", windowFound);
      assertEqual(
        "in flight: the window is in the first segment",
        internals.stateForTests().mountedRange?.segmentStart,
        0,
      );
      filesRow.focus();
      const live = { ...internals.stateForTests() };
      delete live.rows;
      delete live.commits;
      live.loading = true;
      internals.setStateForTests(live);
      const inFlight = pressCommitsDigit();
      assertTrue(
        "in flight: the tab holds focus",
        !inFlight.took && document.activeElement === tab,
      );
      await inFlight.landing;
      await settle();
      assertEqual(
        "in flight: the newest is selected",
        internals.stateForTests().selectedId,
        revisions[0],
      );
      assertTrue(
        "in flight: the newest row takes focus",
        rowAt(0) !== null && document.activeElement === rowAt(0),
      );
      live.loading = false;
      internals.renderPanel();
      await settle();
      assertTrue("in flight: it keeps focus", document.activeElement === rowAt(0));

      // A render while a selected commit loads replaces its row. The selection's own anchor
      // write, when the commit is ready, must not land on the replaced row: the live row
      // stays the list's Tab stop.
      filesRow.focus();
      let releaseDetail = () => {};
      const detailHeld = new Promise((resolve) => (releaseDetail = resolve));
      responses.set(`/api/git/commit/${revisions[1]}`, async () => {
        await detailHeld;
        return detail(revisions[1]);
      });
      const selecting = internals.selectCommit(revisions[1]);
      await settle();
      const replacedRow = rowAt(1);
      assertTrue(
        "replaced: the row shows the selection",
        replacedRow?.classList.contains("selected") === true,
      );
      // Force the list DOM to rebuild so the original row is detached while selectCommit awaits.
      container.querySelector(".git-graph-list")?.replaceChildren();
      internals.renderPanel();
      assertTrue("replaced: the render replaced the row", rowAt(1) !== replacedRow);
      releaseDetail();
      await selecting;
      await settle();
      assertEqual(
        "replaced: the live row is the Tab stop",
        rowAt(1)?.getAttribute("tabindex"),
        "0",
      );
      assertEqual("replaced: the replaced row is not", replacedRow?.getAttribute("tabindex"), "-1");
      delete container.clientHeight;
      container.scrollTop = 0;
    }

    sandbox.MetabrowserShell.activateNavPanel = shellActivate;
    neutralLanding = false;
    document.activeElement = null;
    for (const [id, element] of [
      ["commits-tab", tab],
      ["files-row", filesRow],
      ["files-filter", filter],
    ]) {
      element.remove();
      document.byId.delete(id);
    }
  }

  // ── A newest landing outlives a session recovery ───────────
  //
  // An older commit deep enough to evict page zero, then a return to Commits after the
  // server's history session expired: the landing's reveal replays page zero, the replay
  // answers 410, and recovery rebuilds the walk. Recovery used to restore the older
  // position after the landing had selected the newest commit, leaving its row offscreen
  // and an older row as the list's Tab stop.
  {
    const total = 12;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 5000).toString(16).padStart(40, "0"),
    );
    const deepCommits = revisions.map((revision, index) =>
      commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `deep commit ${index}`),
    );
    const container = document.getElementById("tab-git");
    const deep = internals.emptyState();
    deep.headRevision = revisions[0];
    deep.headRef = "refs/heads/main";
    internals.setStateForTests(deep);
    for (let page = 0; page < 4; page += 1) {
      appendTestPage(deepCommits.slice(page * 2, page * 2 + 2), `history:${page + 1}`);
    }
    const older = internals.stateForTests();
    assertEqual("recovered landing: page zero was evicted", older.pageCache.peek(0), null);
    older.selectedId = revisions[6];
    older.focusedOrdinal = 6;
    delete older.rows;
    delete older.commits;
    internals.setStateForTests(older);
    container.clientHeight = 44;
    container.scrollTop = 132;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    responses.set("/api/git/summary", { is_repo: true, commit_count: total });
    let replays = 0;
    responses.set("/api/git/log", (url) => {
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      if (cursor?.startsWith("test:")) {
        replays += 1;
        return { httpStatus: 410 };
      }
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      return historyPage(page, deepCommits.slice(page * 2, page * 2 + 2), total, revisions[0]);
    });
    for (const revision of revisions.slice(0, 1)) {
      responses.set(`/api/git/commit/${revision}`, {
        is_repo: true,
        commit: commit(revision, [], "newest after recovery"),
        body: "",
        stats: { files_changed: 0, additions: 0, deletions: 0 },
        files: [],
        files_truncated: false,
      });
    }
    neutralLanding = true;
    await panel.restoreCommitLanding();
    for (let tick = 0; tick < 50; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    const landed = internals.stateForTests();
    const anchor = container.querySelector(".git-graph-row[data-roving-anchor]");
    assertEqual("recovered landing: the replay expired once", replays, 1);
    assertEqual("recovered landing: the newest is selected", landed.selectedId, revisions[0]);
    assertEqual("recovered landing: the list is at its top", container.scrollTop, 0);
    assertEqual("recovered landing: the newest row is focused", landed.focusedOrdinal, 0);
    assertEqual("recovered landing: the newest row is the Tab stop", anchor?.dataset.ordinal, "0");
    delete container.clientHeight;
    container.scrollTop = 0;
    neutralLanding = false;
  }

  // ── A recovery the reader left places nothing ──────────────
  //
  // The same expired landing, but the reader switches to Files while recovery's first page
  // is on its way. The scroller is shared, so a recovery that went on to reveal the newest
  // row wrote over the offset Files had put back. Leaving Commits cancels the landing, and
  // recovery now places nothing once Commits is not in front or another owner holds the pane.
  {
    const total = 12;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 7000).toString(16).padStart(40, "0"),
    );
    const deepCommits = revisions.map((revision, index) =>
      commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `left commit ${index}`),
    );
    const container = document.getElementById("tab-git");
    const deep = internals.emptyState();
    deep.headRevision = revisions[0];
    deep.headRef = "refs/heads/main";
    internals.setStateForTests(deep);
    for (let page = 0; page < 4; page += 1) {
      appendTestPage(deepCommits.slice(page * 2, page * 2 + 2), `history:${page + 1}`);
    }
    const older = internals.stateForTests();
    older.selectedId = revisions[6];
    older.focusedOrdinal = 6;
    delete older.rows;
    delete older.commits;
    internals.setStateForTests(older);
    container.clientHeight = 44;
    container.scrollTop = 132;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    });
    let releaseFirstPage = () => {};
    const firstPageHeld = new Promise((resolve) => (releaseFirstPage = resolve));
    let firstPageAsked = false;
    responses.set("/api/git/log", async (url) => {
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      if (cursor?.startsWith("test:")) {
        return { httpStatus: 410 };
      }
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      if (page === 0) {
        firstPageAsked = true;
        await firstPageHeld;
      }
      return historyPage(page, deepCommits.slice(page * 2, page * 2 + 2), total, revisions[0]);
    });
    neutralLanding = true;
    void panel.restoreCommitLanding();
    for (let tick = 0; tick < 50 && !firstPageAsked; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assertTrue("left recovery: recovery's first page is held", firstPageAsked);
    // The reader switches to Files: the shell gives up the pane, which cancels Git's pending
    // work, hides the Commits panel, and puts back the offset Files had in the shared scroller.
    panel.cancelPending();
    sandbox.MetabrowserShell.claimPreview("none");
    neutralLanding = false;
    container.style.display = "none";
    container.scrollTop = 250;
    previewHtml = '<div class="file-view">Files preview</div>';
    const routesBefore = replacedRoutes.length;
    releaseFirstPage();
    for (let tick = 0; tick < 50; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assertEqual("left recovery: Files keeps its offset", container.scrollTop, 250);
    assertEqual(
      "left recovery: the Files preview stays",
      previewHtml,
      '<div class="file-view">Files preview</div>',
    );
    assertEqual("left recovery: no commit takes the address", replacedRoutes.length, routesBefore);
    delete container.style.display;
    delete container.clientHeight;
    container.scrollTop = 0;
  }

  // ── The navigation's Refresh reads the history in place ─────
  //
  // The reader has scrolled the list and selected a row. Refresh (static/refresh-plan.js)
  // reads the history again, and the rows stay on screen, with no skeleton, while the new
  // walk is read as far as the reader had scrolled; then the new rows take their place at
  // the same scroll offset, the selected row still selected.
  {
    const total = 8;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 6000).toString(16).padStart(40, "0"),
    );
    const walk = revisions.map((revision, index) =>
      commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `in place ${index}`),
    );
    const container = document.getElementById("tab-git");
    const shown = internals.emptyState();
    shown.headRevision = revisions[0];
    shown.headRef = "refs/heads/main";
    internals.setStateForTests(shown);
    for (let page = 0; page < 2; page += 1) {
      const wire = historyPage(page, walk.slice(page * 2, page * 2 + 2), total, revisions[0]);
      internals.appendPage(walk.slice(page * 2, page * 2 + 2), wire.cursor, wire);
    }
    const scrolled = internals.stateForTests();
    scrolled.selectedId = revisions[2];
    delete scrolled.rows;
    delete scrolled.commits;
    internals.setStateForTests(scrolled);
    container.clientHeight = 44;
    container.scrollTop = 0;
    internals.renderPanel();
    container.scrollTop = 49;
    internals.renderVirtualRows();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const rowsBefore = [...container.querySelectorAll(".git-graph-row")].map(
      (row) => row.dataset.revision,
    );
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    responses.set("/api/git/summary", { is_repo: true, commit_count: total });
    let pagesAsked = 0;
    responses.set("/api/git/log", (url) => {
      pagesAsked += 1;
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      return historyPage(page, walk.slice(page * 2, page * 2 + 2), total, revisions[0]);
    });
    // The repository read is held, so the list can be looked at while the walk is read.
    const repo = {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    };
    let releaseRepo = () => {};
    const repoHeld = new Promise((resolve) => (releaseRepo = resolve));
    responses.set("/api/git/repo", async () => {
      await repoHeld;
      return repo;
    });
    const refreshed = panel.refresh();
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertTrue(
      "in place: no skeleton while the history is read again",
      container.querySelector(".git-history-skeleton") === null,
    );
    assertEqual(
      "in place: the rows on screen stay while it is read",
      [...container.querySelectorAll(".git-graph-row")].map((row) => row.dataset.revision),
      rowsBefore,
    );
    assertEqual("in place: the scroll offset stays while it is read", container.scrollTop, 49);
    releaseRepo();
    await refreshed;
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertTrue("in place: the history was read again", pagesAsked >= 2);
    assertEqual("in place: the scroll offset is where it was", container.scrollTop, 49);
    assertEqual(
      "in place: the selected row is still selected",
      internals.stateForTests().selectedId,
      revisions[2],
    );
    assertTrue(
      "in place: the selected row is drawn selected",
      container
        .querySelector(`.git-graph-row[data-revision="${revisions[2]}"]`)
        ?.classList.contains("selected") === true,
    );
    delete container.clientHeight;
    container.scrollTop = 0;
  }

  // ── Bounded session recovery ───────────────────────────────
  //
  // A reaped session replays its prefix one request per page against a
  // fresh walk, so a deep pre-expiry position must restore to the
  // bounded PAGE_CACHE_PAGES * LOG_LIMIT depth rather than issuing one
  // request per LOG_LIMIT rows of unbounded prefix.
  {
    const total = 40;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 3000).toString(16).padStart(40, "0"),
    );
    const recoveryCommits = revisions.map((revision, index) =>
      commit(
        revision,
        index + 1 < total ? [revisions[index + 1]] : [],
        `recovery commit ${index}`,
        index === 0
          ? [{ id: "refs/heads/main", name: "main", kind: "branch", is_head: true }]
          : undefined,
      ),
    );
    // A row focused by the keyboard tests would otherwise donate its
    // ordinal to the render pass and mask the staged deep position.
    document.activeElement = null;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    let logCalls = 0;
    responses.set("/api/git/log", (url) => {
      logCalls += 1;
      if (logCalls === 1) {
        return { httpStatus: 410 };
      }
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      return historyPage(page, recoveryCommits.slice(page * 2, page * 2 + 2), total, revisions[0]);
    });
    const expired = internals.emptyState();
    expired.headRevision = revisions[0];
    expired.cursor = "history:9";
    expired.nextPageNumber = 9;
    expired.rowCount = 18;
    expired.focusedOrdinal = 17;
    internals.setStateForTests(expired);
    await internals.loadNextPage(false);
    const recovered = internals.stateForTests();
    assertEqual(
      "recovery: replay is bounded by the page cache depth",
      logCalls,
      // The 410 itself, then pages 0 and 1: rows 0..3 cover the capped
      // restore ordinal of PAGE_CACHE_PAGES * LOG_LIMIT - 1 = 3.
      3,
    );
    assertEqual("recovery: restored rows stop at the cap", recovered.rowCount, 4);
    assertEqual("recovery: focus lands on the capped ordinal", recovered.focusedOrdinal, 3);
    assertTrue("recovery: the rebuilt session is not failed", !recovered.failed);
  }

  // A selection the reader makes while recovery rebuilds the walk keeps its place: recovery
  // gives up restoring the expired position, and asks for no pages to reach it.
  {
    const total = 8;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 6000).toString(16).padStart(40, "0"),
    );
    const walk = revisions.map((revision, index) =>
      commit(revision, index + 1 < total ? [revisions[index + 1]] : [], `rebuilt ${index}`),
    );
    const container = document.getElementById("tab-git");
    document.activeElement = null;
    container.clientHeight = 44;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    });
    responses.set(`/api/git/commit/${revisions[1]}`, {
      is_repo: true,
      commit: commit(revisions[1], [], "chosen during recovery"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    let logCalls = 0;
    responses.set("/api/git/log", (url) => {
      logCalls += 1;
      if (logCalls === 1) {
        return { httpStatus: 410 };
      }
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      if (page === 0) {
        // The reader picks a commit while the rebuilt walk's first page is on its way.
        void internals.selectCommit(revisions[1]);
      }
      return historyPage(page, walk.slice(page * 2, page * 2 + 2), total, revisions[0]);
    });
    const expired = internals.emptyState();
    expired.headRevision = revisions[0];
    expired.cursor = "history:3";
    expired.nextPageNumber = 3;
    expired.rowCount = 6;
    expired.focusedOrdinal = 5;
    internals.setStateForTests(expired);
    await internals.loadNextPage(false);
    for (let tick = 0; tick < 20; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    const kept = internals.stateForTests();
    const anchor = container.querySelector(".git-graph-row[data-roving-anchor]");
    assertEqual("recovery: the reader's selection stands", kept.selectedId, revisions[1]);
    assertEqual("recovery: no page is asked for to restore the old place", logCalls, 2);
    assertEqual("recovery: the reader's row is the Tab stop", anchor?.dataset.ordinal, "1");
    delete container.clientHeight;
    container.scrollTop = 0;
  }

  // ── Recovery takes the rebuilt rows' refs ────────────────
  //
  // A commit's detail carries its refs, which move while its id does not. Expired-session
  // recovery keeps the detail cache so the summary and diff on screen are not redrawn, so a
  // cached detail takes the refs of the rebuilt row: the row, its tooltip, and the summary
  // agree. A cached detail whose row the rebuilt session has not served is fetched again.
  {
    const container = document.getElementById("tab-git");
    const total = 8;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 5000).toString(16).padStart(40, "0"),
    );
    const tagged = revisions[0];
    const deep = revisions[4];
    const ref = (revision, name, kind, extra = {}) => ({
      id: kind === "tag" ? `refs/tags/${name}` : `refs/heads/${name}`,
      name,
      kind,
      revision,
      ...extra,
    });
    let moved = false;
    const refsOf = (revision) => {
      if (revision === tagged) {
        return moved
          ? [
              ref(tagged, "main", "branch", { is_head: true, is_trunk: true }),
              ref(tagged, "moved-tag", "tag"),
            ]
          : [
              ref(tagged, "main", "branch", { is_head: true, is_trunk: true }),
              ref(tagged, "gone-tag", "tag"),
            ];
      }
      if (revision === deep) {
        return [ref(deep, moved ? "deep-now" : "deep-before", "branch")];
      }
      return undefined;
    };
    const commitAt = (index) =>
      commit(
        revisions[index],
        index + 1 < total ? [revisions[index + 1]] : [],
        `ref move commit ${index}`,
        refsOf(revisions[index]),
      );
    document.activeElement = null;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: tagged, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    let expire = false;
    responses.set("/api/git/log", (url) => {
      if (expire) {
        expire = false;
        return { httpStatus: 410 };
      }
      const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
      const page = cursor ? Number(cursor.split(":")[1]) : 0;
      return historyPage(page, [commitAt(page * 2), commitAt(page * 2 + 1)], total, tagged);
    });
    for (const revision of [tagged, deep]) {
      responses.set(`/api/git/commit/${revision}`, () => ({
        is_repo: true,
        commit: commit(revision, [], "ref move detail", refsOf(revision)),
        body: "",
        stats: { files_changed: 1, additions: 1, deletions: 0 },
        files: [],
        files_truncated: false,
      }));
    }
    const detailFetches = (revision) =>
      fetchRequests.filter((request) => request.url.startsWith(`/api/git/commit/${revision}`))
        .length;
    const rowHtml = (revision) =>
      container.querySelectorAll(".git-graph-row").find((row) => row.dataset.revision === revision)
        ?.innerHTML ?? "";
    const hoverTooltip = async (revision) => {
      const row = container
        .querySelectorAll(".git-graph-row")
        .find((candidate) => candidate.dataset.revision === revision);
      shownTooltips.length = 0;
      row._hovered = true;
      row.dispatch("mouseenter");
      await new Promise((resolve) => setTimeout(resolve, 10));
      row._hovered = false;
      row.dispatch("mouseleave");
      return shownTooltips.at(-1)?.html ?? "";
    };
    const mountedRefs = () =>
      document.getElementById("preview-pane").querySelector(".git-commit-refs")?.innerHTML ?? "";

    const fresh = internals.emptyState();
    fresh.headRevision = tagged;
    internals.setStateForTests(fresh);
    await internals.loadNextPage(true);
    await internals.loadNextPage(false);
    await internals.loadNextPage(false);
    internals.renderPanel();
    // Both details cached; the tagged commit's summary is the one on screen.
    await internals.selectCommit(deep);
    await internals.selectCommit(tagged);
    assertContains("ref move: the row starts with the old tag", rowHtml(tagged), "gone-tag");
    assertContains("ref move: the summary starts with the old tag", mountedRefs(), "gone-tag");
    const taggedFetches = detailFetches(tagged);
    const deepFetches = detailFetches(deep);
    const diffRenders = renderedDiffRevisions.length;

    // The session expires and the tag moves to another name; the next page answers 410.
    moved = true;
    expire = true;
    await internals.loadNextPage(false);
    internals.renderPanel();
    const tooltip = await hoverTooltip(tagged);
    assertContains("ref move: the rebuilt row shows the moved tag", rowHtml(tagged), "moved-tag");
    assertNotContains("ref move: the rebuilt row drops the old tag", rowHtml(tagged), "gone-tag");
    assertContains("ref move: the tooltip agrees with its row", tooltip, "moved-tag");
    assertNotContains("ref move: the tooltip drops the old tag", tooltip, "gone-tag");
    assertContains(
      "ref move: the summary on screen agrees with its row",
      mountedRefs(),
      "moved-tag",
    );
    assertNotContains("ref move: the summary drops the old tag", mountedRefs(), "gone-tag");
    assertContains("ref move: the summary keeps its other refs", mountedRefs(), "git-ref-head");
    assertEqual(
      "ref move: the rebuilt row's detail is not fetched again",
      detailFetches(tagged),
      taggedFetches,
    );
    assertEqual(
      "ref move: recovery does not redraw the diff",
      renderedDiffRevisions.length,
      diffRenders,
    );

    // The deep commit's row is past the replay depth, so its cached refs are unconfirmed:
    // selecting it asks again, and draws the refs the server has now.
    await internals.selectCommit(deep);
    assertEqual(
      "ref move: an unconfirmed detail is fetched again",
      detailFetches(deep),
      deepFetches + 1,
    );
    assertContains("ref move: the refetched summary has the current refs", previewHtml, "deep-now");
    assertNotContains(
      "ref move: the refetched summary drops the old refs",
      previewHtml,
      "deep-before",
    );
  }

  // ── Refs stay current through every rebuild ───────────────
  //
  // A detail's refs are true for the history session they were read in. Each case below
  // fails without the session stamp on details and the summary on screen: a selected
  // commit recovery does not replay (B1), work that outlives a rebuild (B2), a refetched
  // detail after eviction (B3), and the summary record after its view goes (B4).
  {
    const container = document.getElementById("tab-git");
    const total = 8;
    const revisions = Array.from({ length: total }, (_value, index) =>
      (index + 6000).toString(16).padStart(40, "0"),
    );
    const at = (index) => revisions[index];
    let moved = false;
    let headRef = "refs/heads/main";
    let expire = false;
    // Each commit carries one branch whose name says whether the refs have moved yet.
    const refsOf = (revision) => {
      const name = `b${revisions.indexOf(revision)}-${moved ? "now" : "old"}`;
      return [{ id: `refs/heads/${name}`, name, kind: "branch", revision }];
    };
    const detailFor = (revision) => ({
      is_repo: true,
      commit: commit(revision, [], "session stamp detail", refsOf(revision)),
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    const serveDetail = (revision) =>
      responses.set(`/api/git/commit/${revision}`, () => detailFor(revision));
    const serveAll = () => {
      responses.set("/api/git/repo", () => ({
        is_repo: true,
        root: "",
        head: { ref: headRef, revision: at(0), detached: false, unborn: false },
      }));
      responses.set("/api/git/refs", { is_repo: true, refs: [] });
      responses.set("/api/git/log", (url) => {
        if (expire) {
          expire = false;
          return { httpStatus: 410 };
        }
        const cursor = new URL(`http://metabrowser.invalid${url}`).searchParams.get("cursor");
        const page = cursor ? Number(cursor.split(":")[1]) : 0;
        const commits = [page * 2, page * 2 + 1].map((index) =>
          commit(
            at(index),
            index + 1 < total ? [at(index + 1)] : [],
            `stamp ${index}`,
            refsOf(at(index)),
          ),
        );
        return historyPage(page, commits, total, at(0));
      });
      for (const revision of revisions) {
        serveDetail(revision);
      }
    };
    const detailFetches = (revision) =>
      fetchRequests.filter((request) => request.url.startsWith(`/api/git/commit/${revision}`))
        .length;
    const mountedRefs = () =>
      document.getElementById("preview-pane").querySelector(".git-commit-refs")?.innerHTML ?? "";
    const tick = () => new Promise((resolve) => setTimeout(resolve, 10));
    // Rows 0..5 loaded and a cursor left for page 3, so the next page request can expire.
    // Recovery replays at most rows 0..3, so row 4 is past its depth.
    const freshSession = async () => {
      moved = false;
      headRef = "refs/heads/main";
      expire = false;
      serveAll();
      document.activeElement = null;
      const fresh = internals.emptyState();
      fresh.headRevision = at(0);
      fresh.headRef = headRef;
      internals.setStateForTests(fresh);
      await internals.loadNextPage(true);
      await internals.loadNextPage(false);
      await internals.loadNextPage(false);
      internals.renderPanel();
    };
    const expireAndRecover = async () => {
      moved = true;
      expire = true;
      await internals.loadNextPage(false);
      internals.renderPanel();
    };
    const rowFor = (revision) =>
      container.querySelectorAll(".git-graph-row").find((row) => row.dataset.revision === revision);

    // B1: the selected commit is past the replay depth, so no rebuilt row confirms its
    // refs; recovery reads them again and replaces only the refs group.
    await freshSession();
    await internals.selectCommit(at(4));
    assertContains("B1 recovery: the summary starts with the old branch", mountedRefs(), "b4-old");
    let diffRenders = renderedDiffRevisions.length;
    let comparisons = comparisonFetches.length;
    await expireAndRecover();
    assertContains(
      "B1 recovery: an unreplayed selection takes its current refs",
      mountedRefs(),
      "b4-now",
    );
    assertNotContains(
      "B1 recovery: an unreplayed selection drops its old refs",
      mountedRefs(),
      "b4-old",
    );
    assertEqual(
      "B1 recovery: the diff is not drawn again",
      renderedDiffRevisions.length,
      diffRenders,
    );
    assertEqual(
      "B1 recovery: the comparison is not fetched again",
      comparisonFetches.length,
      comparisons,
    );

    // B1: a full refresh whose first page does not hold the commit on screen.
    await freshSession();
    await internals.selectCommit(at(4));
    assertContains("B1 refresh: the summary starts with the old branch", mountedRefs(), "b4-old");
    diffRenders = renderedDiffRevisions.length;
    comparisons = comparisonFetches.length;
    moved = true;
    headRef = "refs/heads/other";
    registeredPanel.onShow();
    for (let attempt = 0; attempt < 10 && !mountedRefs().includes("b4-now"); attempt += 1) {
      await tick();
    }
    assertContains(
      "B1 refresh: a summary off the first page takes its current refs",
      mountedRefs(),
      "b4-now",
    );
    assertEqual(
      "B1 refresh: the diff is not drawn again",
      renderedDiffRevisions.length,
      diffRenders,
    );
    assertEqual(
      "B1 refresh: the comparison is not fetched again",
      comparisonFetches.length,
      comparisons,
    );

    // B2: a selection staged with old refs waits for the diff's assets while the history
    // is rebuilt; it installs with the refs the rebuilt session confirmed.
    await freshSession();
    const ensureKindAssets = sandbox.metabrowser.ensureKindAssets;
    let releaseAssets = () => {};
    sandbox.metabrowser.ensureKindAssets = () =>
      new Promise((resolve) => {
        releaseAssets = resolve;
      });
    const staging = internals.selectCommit(at(0));
    await tick();
    await expireAndRecover();
    releaseAssets();
    await staging;
    await tick();
    sandbox.metabrowser.ensureKindAssets = ensureKindAssets;
    assertContains(
      "B2 staged: the installed summary has the current refs",
      mountedRefs(),
      "b0-now",
    );
    assertNotContains(
      "B2 staged: the installed summary drops the old refs",
      mountedRefs(),
      "b0-old",
    );

    // B2: the selected row's detail was evicted, so hovering it reads the detail without a
    // preparation; that read answers after the rebuild with the old refs, and must not put
    // them back in the cache or on the tooltip.
    await freshSession();
    await internals.selectCommit(at(0));
    for (const index of [1, 2, 3]) {
      await internals.fetchCommitDetail(at(index));
    }
    const oldDetail = detailFor(at(0));
    let answerHover = () => {};
    responses.set(
      `/api/git/commit/${at(0)}`,
      () =>
        new Promise((resolve) => {
          answerHover = () => resolve(oldDetail);
        }),
    );
    const hovered = rowFor(at(0));
    shownTooltips.length = 0;
    hovered._hovered = true;
    hovered.dispatch("mouseenter");
    await tick();
    await expireAndRecover();
    serveDetail(at(0));
    answerHover();
    await tick();
    hovered._hovered = false;
    hovered.dispatch("mouseleave");
    const afterHover = await internals.fetchCommitDetail(at(0));
    assertEqual(
      "B2 hover: a read that outlived its session leaves no old refs in the cache",
      afterHover?.commit.refs?.map((ref) => ref.name),
      ["b0-now"],
    );
    assertTrue(
      "B2 hover: the tooltip never shows the old refs",
      !shownTooltips.some((tip) => tip.html.includes("b0-old")),
    );

    // B3: a detail cached before recovery, past its replay depth, is evicted; reading it
    // twice afterward fetches it once. Twice over, for repeated recovery and eviction.
    for (const round of [1, 2]) {
      await freshSession();
      for (const index of [0, 1, 4]) {
        await internals.fetchCommitDetail(at(index));
      }
      await expireAndRecover();
      for (const index of [2, 3, 5]) {
        await internals.fetchCommitDetail(at(index));
      }
      const before = detailFetches(at(4));
      await internals.fetchCommitDetail(at(4));
      await internals.fetchCommitDetail(at(4));
      assertEqual(
        `B3 round ${round}: an evicted, refetched detail is read from the cache the second time`,
        detailFetches(at(4)),
        before + 1,
      );
    }

    // B4: the summary record goes with its view: when another owner takes the preview,
    // when a selection fails, and never when a retired view is disposed after a newer one.
    await freshSession();
    await internals.selectCommit(at(0));
    assertEqual("B4: the summary on screen is recorded", internals.mountedSummaryRevision(), at(0));
    const handoff = panel.cancelPending();
    assertEqual(
      "B4: a relinquished view releases its summary",
      internals.mountedSummaryRevision(),
      null,
    );
    await internals.selectCommit(at(1));
    assertEqual("B4: the next view records its summary", internals.mountedSummaryRevision(), at(1));
    handoff?.();
    assertEqual(
      "B4: disposing the retired view keeps the newer summary",
      internals.mountedSummaryRevision(),
      at(1),
    );
    responses.set(`/api/git/commit/${at(5)}`, {
      httpStatus: 404,
      body: { error: "commit not found", code: "commit_not_found" },
    });
    await internals.selectCommit(at(5));
    assertEqual(
      "B4: a failed selection releases the summary",
      internals.mountedSummaryRevision(),
      null,
    );

    // C1: a read that would confirm the refs of the summary on screen fails. The summary
    // shows no refs rather than the old session's, and the diff is left alone; the next
    // page to arrive tries again. Through recovery, a full refresh, and a staged install.
    const failDetail = (revision) =>
      responses.set(`/api/git/commit/${revision}`, {
        httpStatus: 500,
        body: { error: "boom", code: "internal" },
      });
    await freshSession();
    await internals.selectCommit(at(4));
    diffRenders = renderedDiffRevisions.length;
    comparisons = comparisonFetches.length;
    failDetail(at(4));
    await expireAndRecover();
    assertNotContains("C1 recovery: a failed read shows no old refs", mountedRefs(), "b4-old");
    assertEqual("C1 recovery: the summary shows no refs", mountedRefs(), "");
    assertEqual(
      "C1 recovery: the diff is not drawn again",
      renderedDiffRevisions.length,
      diffRenders,
    );
    assertEqual(
      "C1 recovery: the comparison is not fetched again",
      comparisonFetches.length,
      comparisons,
    );
    serveDetail(at(4));
    await internals.loadNextPage(false);
    await tick();
    assertContains(
      "C1 recovery: the next page to arrive confirms the refs",
      mountedRefs(),
      "b4-now",
    );

    await freshSession();
    await internals.selectCommit(at(4));
    failDetail(at(4));
    moved = true;
    headRef = "refs/heads/other";
    registeredPanel.onShow();
    for (let attempt = 0; attempt < 10 && mountedRefs().includes("b4-old"); attempt += 1) {
      await tick();
    }
    await tick();
    assertNotContains("C1 refresh: a failed read shows no old refs", mountedRefs(), "b4-old");
    serveDetail(at(4));
    registeredPanel.onShow();
    for (let attempt = 0; attempt < 10 && !mountedRefs().includes("b4-now"); attempt += 1) {
      await tick();
    }
    assertContains(
      "C1 refresh: showing the panel again confirms the refs",
      mountedRefs(),
      "b4-now",
    );

    await freshSession();
    sandbox.metabrowser.ensureKindAssets = () =>
      new Promise((resolve) => {
        releaseAssets = resolve;
      });
    const stagingDeep = internals.selectCommit(at(4));
    await tick();
    failDetail(at(4));
    await expireAndRecover();
    releaseAssets();
    await stagingDeep;
    await tick();
    sandbox.metabrowser.ensureKindAssets = ensureKindAssets;
    assertNotContains("C1 staged: a failed read installs no old refs", mountedRefs(), "b4-old");
    serveDetail(at(4));

    // C2: a confirmation still waiting on its read does not keep a summary that was taken
    // off the screen alive.
    const v8 = require("node:v8");
    v8.setFlagsFromString("--expose-gc");
    const collect = vm.runInNewContext("gc");
    await freshSession();
    await internals.selectCommit(at(4));
    let answerDeep = () => {};
    responses.set(
      `/api/git/commit/${at(4)}`,
      () =>
        new Promise((resolve) => {
          answerDeep = () => resolve(detailFor(at(4)));
        }),
    );
    const identityRef = new WeakRef(
      document.getElementById("preview-pane").querySelector(".git-commit-identity"),
    );
    const recovering = expireAndRecover();
    await tick();
    panel.cancelPending();
    sandbox.MetabrowserShell.renderPreviewHtml(
      "<div>elsewhere</div>",
      sandbox.MetabrowserShell.claimPreview("file"),
    );
    stagedPreviewNodes.length = 0;
    previewNode = null;
    await tick();
    collect();
    await tick();
    collect();
    assertTrue(
      "C2: a pending confirmation does not keep a disposed summary alive",
      identityRef.deref() === undefined,
    );
    answerDeep();
    await recovering;
    serveDetail(at(4));

    // D1: Automatic in-place refresh after the refs moved, when the repository request fails,
    // with a 500 and with a rejection. The summary shows none of the old session's refs, its
    // diff stays, and the retry that succeeds confirms the refs.
    for (const failure of ["500", "rejection"]) {
      await freshSession();
      await internals.selectCommit(at(0));
      assertContains(
        `D1 ${failure}: the summary starts with the old branch`,
        mountedRefs(),
        "b0-old",
      );
      diffRenders = renderedDiffRevisions.length;
      comparisons = comparisonFetches.length;
      moved = true;
      responses.set(
        "/api/git/repo",
        failure === "500"
          ? { httpStatus: 500, body: {} }
          : () => {
              throw new Error("the network went away");
            },
      );
      // The next page says the history changed, which triggers an automatic in-place refresh.
      responses.set("/api/git/log", {
        httpStatus: 409,
        body: { error: "git history changed; refresh required", code: "history_stale" },
      });
      await internals.loadNextPage(false);
      for (let attempt = 0; attempt < 20 && !internals.stateForTests().failed; attempt += 1) {
        await tick();
      }
      assertTrue(`D1 ${failure}: the automatic refresh failed`, internals.stateForTests().failed);
      assertEqual(`D1 ${failure}: the summary shows no refs`, mountedRefs(), "");
      assertEqual(
        `D1 ${failure}: the diff is not drawn again`,
        renderedDiffRevisions.length,
        diffRenders,
      );
      assertEqual(
        `D1 ${failure}: the comparison is not fetched again`,
        comparisonFetches.length,
        comparisons,
      );
      serveAll();
      container.querySelector(".git-panel-retry")?.dispatch("click");
      for (let attempt = 0; attempt < 20 && !mountedRefs().includes("b0-now"); attempt += 1) {
        await tick();
      }
      assertContains(
        `D1 ${failure}: the refresh that succeeds confirms the refs`,
        mountedRefs(),
        "b0-now",
      );
      assertEqual(
        `D1 ${failure}: the diff stays through the retry`,
        renderedDiffRevisions.length,
        diffRenders,
      );
    }

    // C3: the selected row's evicted detail is read on hover without a preparation, and
    // the panel is torn down before it answers. The late answer starts no further read
    // and puts nothing in the cleared cache.
    await freshSession();
    await internals.selectCommit(at(0));
    for (const index of [1, 2, 3]) {
      await internals.fetchCommitDetail(at(index));
    }
    let answerLate = () => {};
    const lateDetail = detailFor(at(0));
    responses.set(
      `/api/git/commit/${at(0)}`,
      () =>
        new Promise((resolve) => {
          answerLate = () => resolve(lateDetail);
        }),
    );
    const lateRow = rowFor(at(0));
    lateRow._hovered = true;
    lateRow.dispatch("mouseenter");
    await tick();
    internals.teardown();
    serveDetail(at(0));
    const beforeLate = detailFetches(at(0));
    answerLate();
    await tick();
    await tick();
    lateRow._hovered = false;
    const afterLate = detailFetches(at(0));
    assertEqual("C3: a hover answered after teardown reads nothing more", afterLate, beforeLate);
    await internals.fetchCommitDetail(at(0));
    assertEqual("C3: the cleared cache stays empty", detailFetches(at(0)), afterLate + 1);
    // Put the panel back for the cases after this one.
    await panel.init();
    registeredPanel.onShow();
    await tick();
  }

  // ── A stale cursor automatically refreshes in place (bounded) ──
  //
  // `history_stale` means the refs the walk was fingerprinted by moved, as
  // a mirror refresh or a branch update does. The panel clears kept
  // comparisons and starts a fresh in-place walk automatically, preserving
  // the selected commit without asking the reader to click Refresh. If the
  // repository keeps churning past MAX_STALE_AUTO_REFRESHES consecutive
  // stale responses, it falls back to a retryable page failure rather than
  // looping unboundedly.
  {
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: SHA_A, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    let staleCalls = 0;
    responses.set("/api/git/log", () => {
      staleCalls += 1;
      if (staleCalls === 1) {
        return {
          httpStatus: 409,
          body: { error: "git history changed; refresh required", code: "history_stale" },
        };
      }
      return historyPage(0, [commit(SHA_B, [], "reloaded automatically")], 1, SHA_A);
    });
    const open = internals.emptyState();
    open.headRevision = SHA_A;
    open.selectedId = SHA_B;
    internals.setStateForTests(open);
    appendTestPage([commit(SHA_A, [SHA_B], "on screen")], "history:1");
    const before = internals.stateForTests();
    assertEqual("stale: one row on screen before the next page", before.rowCount, 1);
    // A replace ref or a graft among the moved refs can change a kept comparison's answer.
    internals.clearComparisonCache();
    await internals.beginDiffPreparation("5a".repeat(20), null).comparison;
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertEqual("stale: a comparison is kept before", internals.comparisonCacheStats().entries, 1);
    await internals.loadNextPage(false);
    assertEqual(
      "stale: a stale walk forgets kept comparisons",
      internals.comparisonCacheStats().entries,
      0,
    );
    const reloaded = internals.stateForTests();
    assertEqual("stale: automatic in-place refresh re-read the walk", staleCalls, 2);
    assertTrue("stale: automatic refresh succeeded without failure", !reloaded.failed);
    assertEqual("stale: the new walk has its own rows", reloaded.commits[0]?.id, SHA_B);
    assertEqual(
      "stale: selected commit is preserved across auto-refresh",
      reloaded.selectedId,
      SHA_B,
    );
    const panelNode = document.getElementById("tab-git");
    assertEqual(
      "stale: no manual stale-history notice is shown",
      panelNode.querySelector(".git-history-stale"),
      null,
    );

    // Continuous churn (A1): real server returns 200 for initial page 0 (no cursor) and
    // 409 history_stale for continuation cursors. Page-0 success must not reset
    // staleAutoRefreshes, so auto-refreshes stop at MAX_STALE_AUTO_REFRESHES (2) and
    // surface a retryable failure with retryStaleRefresh = true.
    let churnPage0Calls = 0;
    let churnContCalls = 0;
    responses.set("/api/git/log", (url) => {
      const parsed = new URL(url, "http://localhost");
      if (!parsed.searchParams.get("cursor")) {
        churnPage0Calls += 1;
        return {
          ...historyPage(0, [commit(SHA_A, [SHA_B], `churn-${churnPage0Calls}`)], 2, SHA_A),
          cursor: `history:${churnPage0Calls}`,
        };
      }
      churnContCalls += 1;
      return {
        httpStatus: 409,
        body: { error: "git history changed; refresh required", code: "history_stale" },
      };
    });
    const churning = internals.emptyState();
    churning.headRevision = SHA_A;
    internals.setStateForTests(churning);
    appendTestPage([commit(SHA_A, [SHA_B], "churning")], "history:0");
    // Stale hit 1 -> auto-refresh 1 (page 0 succeeds, counter stays 1).
    await internals.loadNextPage(false);
    assertEqual("stale churn: 1st hit triggers 1st auto-refresh", churnPage0Calls, 1);
    assertTrue("stale churn: 1st hit does not fail", !internals.stateForTests().failed);
    // Stale hit 2 -> auto-refresh 2 (page 0 succeeds, counter stays 2).
    await internals.loadNextPage(false);
    assertEqual("stale churn: 2nd hit triggers 2nd auto-refresh", churnPage0Calls, 2);
    assertTrue("stale churn: 2nd hit does not fail", !internals.stateForTests().failed);
    // Stale hit 3 -> budget exhausted (MAX_STALE_AUTO_REFRESHES = 2), stops with Retry.
    await internals.loadNextPage(false);
    assertEqual("stale churn: 3rd hit does not start a 3rd auto-refresh", churnPage0Calls, 2);
    assertEqual("stale churn: 3 continuation attempts observed", churnContCalls, 3);
    assertTrue(
      "stale churn: stops with retryable failure instead of looping",
      internals.stateForTests().failed,
    );
    assertTrue(
      "stale churn: flags retryStaleRefresh so Retry starts a fresh walk",
      internals.stateForTests().retryStaleRefresh,
    );
    responses.set("/api/git/log", historyPage(0, [commit(SHA_B, [], "after retry")], 1, SHA_A));
    const retry =
      panelNode.querySelector(".git-history-retry") ?? panelNode.querySelector(".git-panel-retry");
    assertTrue("stale churn: Retry control is available", retry);
    retry?.dispatch("click");
    for (let tick = 0; tick < 50 && internals.stateForTests().commits[0]?.id !== SHA_B; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    for (let tick = 0; tick < 50 && internals.stateForTests().loading; tick += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assertEqual(
      "stale churn: Retry recovers the walk",
      internals.stateForTests().commits[0]?.id,
      SHA_B,
    );
    assertTrue(
      "stale churn: Retry clears retryStaleRefresh",
      !internals.stateForTests().retryStaleRefresh,
    );

    // B1: loadPage finally must not call renderPanel -> scheduleRangeLoad before handing
    // off to refreshHistory({ supersede: true }), or an evicted-page replay issues a
    // duplicate stale cursor request and drops the auto-refresh.
    let staleReplayCalls = 0;
    let freshWalkCalls = 0;
    responses.set("/api/git/log", (url) => {
      const parsed = new URL(url, "http://localhost");
      const cursor = parsed.searchParams.get("cursor");
      if (cursor) {
        staleReplayCalls += 1;
        return {
          httpStatus: 409,
          body: { error: "git history changed; refresh required", code: "history_stale" },
        };
      }
      freshWalkCalls += 1;
      return historyPage(0, [commit(SHA_B, [], "recovered")], 1, SHA_A);
    });
    const reentrant = internals.emptyState();
    reentrant.headRevision = SHA_A;
    internals.setStateForTests(reentrant);
    appendTestPage([commit(SHA_A, [SHA_B], "p0")], "history:1");
    appendTestPage([commit(SHA_B, [], "p1")], null);
    // Evict cached pages while keeping rowCount and cursorByPage so renderVirtualRows sees
    // mounted < visible and would synchronously call scheduleRangeLoad if loadPage's finally
    // called renderPanel before handing off to refreshHistory.
    const cur = internals.stateForTests();
    cur.pageCache.clear();
    cur.cursorByPage.set(0, "history:0");
    cur.failed = true;
    cur.failedPage = 0;
    cur.retryCursor = "history:0";
    cur.retryInitial = false;
    internals.setStateForTests(cur);
    await internals.retryFailedPage();
    assertEqual(
      "stale handoff (B1): stale cursor requested once, no duplicate from finally renderPanel",
      staleReplayCalls,
      1,
    );
    assertEqual("stale handoff (B1): refreshHistory runs and completes", freshWalkCalls, 1);
    assertTrue(
      "stale handoff (B1): walk recovered without failure",
      !internals.stateForTests().failed,
    );
    internals.setStateForTests(internals.emptyState());

    // D1: multi-page stale replay with the production 8-page cache and 2 rows/page.
    // Rows 4-5 are visible (pages 0, 1, 2 loaded), row 4 is selected, and page 3 goes
    // stale. Each replay gets pages 0 and 1 (an intermediate continuation succeeds), then
    // hits 409 history_stale on page 2. The successful page 1 must NOT replenish the
    // retry budget: auto-refresh must stop after exactly MAX_STALE_AUTO_REFRESHES (2)
    // restarts, release paint with a working Retry button, and preserve selection.
    {
      const savedPanel = sandbox.MetabrowserGitPanel;
      const savedCachePages = sandbox.METABROWSER_SETTINGS.GIT_HISTORY_PAGE_CACHE_PAGES;
      const savedRegisteredPanel = registeredPanel;
      const scroller = document.getElementById("tab-git");
      const savedClientHeight = scroller.clientHeight;
      const savedScrollTop = scroller.scrollTop;
      sandbox.METABROWSER_SETTINGS.GIT_HISTORY_PAGE_CACHE_PAGES = 8;
      try {
        const gitPanelSource = fs.readFileSync(
          path.join(repoRoot, "src/metabrowser/static", "git-panel.js"),
          "utf-8",
        );
        vm.runInContext(gitPanelSource, sandbox, { filename: "git-panel.js" });
        const deepPanel = sandbox.MetabrowserGitPanel;
        const deepInternals = deepPanel._internals;
        let deepRestarts = 0;
        let deepPage1Hits = 0;
        let deepPage2Hits = 0;
        let allowPage2 = false;
        const pageCommits = [
          [commit(SHA_A, [SHA_B], "d1-0"), commit(SHA_B, [SHA_C], "d1-1")],
          [commit(SHA_C, [SHA_D], "d1-2"), commit(SHA_D, [SHA_E], "d1-3")],
          [commit(SHA_E, [SHA_F], "d1-4"), commit(SHA_F, [], "d1-5")],
        ];
        responses.set("/api/git/log", (url) => {
          const parsed = new URL(url, "http://localhost");
          const cursor = parsed.searchParams.get("cursor");
          if (!cursor) {
            deepRestarts += 1;
            return {
              ...historyPage(0, pageCommits[0], 8, SHA_A),
              cursor: `d1-walk-${deepRestarts}:p1`,
            };
          }
          if (cursor.endsWith(":p1")) {
            deepPage1Hits += 1;
            return {
              ...historyPage(1, pageCommits[1], 8, SHA_A),
              cursor: cursor.replace(":p1", ":p2"),
            };
          }
          if (cursor.endsWith(":p2")) {
            deepPage2Hits += 1;
            if (allowPage2) {
              return {
                ...historyPage(2, pageCommits[2], 6, SHA_A),
                cursor: null,
              };
            }
            return {
              httpStatus: 409,
              body: { error: "git history changed; refresh required", code: "history_stale" },
            };
          }
          // Initial page 3 request goes stale.
          return {
            httpStatus: 409,
            body: { error: "git history changed; refresh required", code: "history_stale" },
          };
        });
        await deepPanel.init();
        const deepState = deepInternals.emptyState();
        deepState.headRevision = SHA_A;
        deepState.selectedId = SHA_E;
        deepInternals.setStateForTests(deepState);
        for (let pageIndex = 0; pageIndex < 3; pageIndex += 1) {
          deepInternals.appendPage(
            pageCommits[pageIndex],
            pageIndex === 2 ? "initial:p3" : `initial:p${pageIndex + 1}`,
            historyPage(pageIndex, pageCommits[pageIndex], 8, SHA_A),
          );
        }
        // Scroll so rows 4-5 are visible on screen (`visibleEnd = 6` -> target place `through = 6`).
        const rowPitch = sandbox.MetabrowserGitGraph.SWIMLANE_HEIGHT;
        scroller.clientHeight = rowPitch * 2;
        scroller.scrollTop = rowPitch * 4;
        deepInternals.renderPanel();
        await deepInternals.loadNextPage(false);
        assertEqual(
          "D1 multi-page churn: exactly 2 restarts despite page 1 succeeding on each replay",
          deepRestarts,
          2,
        );
        assertEqual(
          "D1 multi-page churn: intermediate page 1 succeeded on both replays",
          deepPage1Hits,
          2,
        );
        assertEqual("D1 multi-page churn: page 2 hit stale on both replays", deepPage2Hits, 2);
        assertTrue(
          "D1 multi-page churn: surfaces retryable failure after budget exhausted",
          deepInternals.stateForTests().failed && deepInternals.stateForTests().retryStaleRefresh,
        );
        assertEqual(
          "D1 multi-page churn: preserves selected row across bounded restarts",
          deepInternals.stateForTests().selectedId,
          SHA_E,
        );
        const deepRetry =
          panelNode.querySelector(".git-history-retry") ??
          panelNode.querySelector(".git-panel-retry");
        assertTrue(
          "D1 multi-page churn: releases paint and exposes working Retry button",
          Boolean(deepRetry),
        );
        allowPage2 = true;
        deepRetry?.dispatch("click");
        for (
          let tick = 0;
          tick < 50 &&
          (deepInternals.stateForTests().loading || deepInternals.stateForTests().rowCount < 6);
          tick += 1
        ) {
          await new Promise((resolve) => setTimeout(resolve, 0));
        }
        assertEqual(
          "D1 multi-page churn: Retry recovers all 6 rows to the saved place",
          deepInternals.stateForTests().rowCount,
          6,
        );
        assertTrue(
          "D1 multi-page churn: Retry clears failed and retryStaleRefresh",
          !deepInternals.stateForTests().failed && !deepInternals.stateForTests().retryStaleRefresh,
        );
        assertEqual(
          "D1 multi-page churn: Retry preserves selected row",
          deepInternals.stateForTests().selectedId,
          SHA_E,
        );
        deepInternals.setStateForTests(deepInternals.emptyState());
      } finally {
        scroller.clientHeight = savedClientHeight;
        scroller.scrollTop = savedScrollTop;
        registeredPanel = savedRegisteredPanel;
        sandbox.METABROWSER_SETTINGS.GIT_HISTORY_PAGE_CACHE_PAGES = savedCachePages;
        sandbox.MetabrowserGitPanel = savedPanel;
      }
    }
  }

  // ── Teardown restores the shared scroller ──────────────────
  //
  // The focus-suspension path writes tabindex onto the shell-owned
  // scroller. Teardown must remove it: the tree keeps using that node
  // after the Git panel is gone.
  {
    const scroller = document.getElementById("tab-git");
    scroller.setAttribute("tabindex", "-1");
    responses.set("/api/git/log", { is_repo: false, reason: "not_a_repo" });
    const gone = internals.stateForTests();
    gone.cursor = "history:1";
    gone.nextPageNumber = 1;
    internals.setStateForTests(gone);
    await internals.loadNextPage(false);
    assertEqual(
      "teardown: shared scroller focusability is restored",
      scroller.getAttribute("tabindex"),
      null,
    );
  }

  // ── History header tally ───────────────────────────────────
  //
  // The Git tab's counterpart of the file tree's "N files (size)" row:
  // rendered pending with the first page, filled by a later request.
  {
    document.activeElement = null;
    const nowSeconds = Math.floor(Date.now() / 1000);
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: SHA_A, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    responses.set("/api/git/log", historyPage(0, [commit(SHA_A, [], "tally commit")], 1, SHA_A));
    let summaryRequested = false;
    responses.set("/api/git/summary", () => {
      summaryRequested = true;
      return {
        is_repo: true,
        commit_count: 10345,
        first_commit_at: nowSeconds - 2 * 365 * 24 * 60 * 60,
      };
    });
    internals.setStateForTests(internals.emptyState());
    registeredPanel.onShow();
    await new Promise((resolve) => setTimeout(resolve, 0));
    await new Promise((resolve) => setTimeout(resolve, 0));
    assertTrue("tally: the summary loads on its own request", summaryRequested);
    const container = document.getElementById("tab-git");
    assertContains("tally: commit count renders", container.textContent, "10,345 commits");
    // The count is a count summary's bold number, its word in the line's weight
    // (docs/design-system.md, "Count Summaries Bold Their Numbers").
    const tallyCount = container.querySelector(".git-history-summary-count");
    assertEqual(
      "tally: the count is the bold number, apart from its word",
      tallyCount?.children.map((node) => [node.className, node.textContent]),
      [
        ["summary-number", "10,345"],
        ["", " commits"],
      ],
    );
    assertContains("tally: begun wording renders", container.textContent, "begun");
    const tallyAge = container.querySelector(".git-history-summary-age");
    assertTrue("tally: age value is present", tallyAge !== null);
    assertEqual("tally: age value uses the shared formatter", tallyAge?.textContent, "2y");
    responses.delete("/api/git/summary");
  }

  // ── A commit the repository does not have ──────────────────
  {
    responses.clear();
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const notFound = {
      httpStatus: 404,
      body: { error: "unknown revision", code: "commit_not_found" },
    };
    const SHA_MISSING = "2".repeat(40);
    const SHA_SHALLOW = "b2".repeat(20);
    const SHA_BROKEN = "3".repeat(40);
    const SHA_UNFETCHED = "4".repeat(40);
    const SHA_LEFT = "5".repeat(40);

    // A folder has no mirror to fetch into: the commit is simply not there.
    freshnessController = null;
    responses.set(`/api/git/commit/${SHA_MISSING}`, notFound);
    await internals.selectCommit(SHA_MISSING);
    await tick();
    assertContains(
      "missing commit: a folder names the miss",
      previewHtml,
      "This commit was not found",
    );
    assertContains(
      "missing commit: a folder says where it looked",
      previewHtml,
      "This commit is not in the repository.",
    );
    assertNotContains("missing commit: not a load failure", previewHtml, "Could not load");
    assertEqual(
      "missing commit: a folder offers no fetch",
      previewNode.querySelector(".git-commit-missing-retry"),
      null,
    );
    assertEqual("missing commit: state on the element", previewNode.dataset.state, "not_found");
    assertEqual("missing commit: no hosted repository", previewNode.querySelector("a"), null);

    const hosted = {
      host: "github.com",
      owner: "example",
      name: "docs",
      revision: SHA_A,
      branch: "main",
      served_prefix: "",
    };
    sandbox.metabrowser.repository = hosted;
    responses.set(`/api/git/commit/${SHA_SHALLOW}`, notFound);
    await internals.selectCommit(SHA_SHALLOW);
    await tick();
    const outside = previewNode.querySelector("a");
    assertEqual(
      "missing commit: fallback names the exact commit on GitHub",
      outside?.getAttribute("href"),
      `https://github.com/example/docs/commit/${SHA_SHALLOW}`,
    );
    assertEqual("missing commit: fallback is labeled", outside?.textContent, "View on GitHub");
    assertEqual(
      "missing commit: fallback opens in a new tab",
      outside?.getAttribute("target"),
      "_blank",
    );
    assertEqual(
      "missing commit: fallback isolates the opened page",
      outside?.getAttribute("rel"),
      "noopener noreferrer",
    );

    assertEqual(
      "missing commit: fallback has the external link mark",
      outside?.querySelector(".external-link-icon")?.getAttribute("data-external-kind"),
      "github",
    );

    sandbox.metabrowser.repository = { ...hosted, name: ".." };
    await internals.selectCommit(SHA_MISSING);
    await tick();
    assertEqual("missing commit: invalid repository name", previewNode.querySelector("a"), null);
    sandbox.metabrowser.repository = hosted;

    // A request that failed is still a load failure, not a missing commit.
    responses.set(`/api/git/commit/${SHA_BROKEN}`, {
      httpStatus: 500,
      body: { error: "git command failed" },
    });
    await internals.selectCommit(SHA_BROKEN);
    await tick();
    assertContains(
      "failed commit: says it could not load",
      previewHtml,
      "Could not load this commit.",
    );

    // The diff plugin's load is refused when the SDK's view helpers cannot be fetched.
    // The commit's own detail still stands and its diff says it could not load. The
    // refusal arrives before the detail does, and nothing awaits it until then: left
    // unhandled, it would end this session here.
    const SHA_NO_ASSETS = "8".repeat(40);
    responses.set(`/api/git/commit/${SHA_NO_ASSETS}`, async () => {
      await new Promise((resolve) => setTimeout(resolve, 5));
      return {
        is_repo: true,
        commit: commit(SHA_NO_ASSETS, [], "diff assets refused"),
        body: "",
        stats: { files_changed: 1, additions: 1, deletions: 0 },
        files: [{ path: "one.js", status: "modified", additions: 1, deletions: 0 }],
        files_truncated: false,
      };
    });
    const ensureKindAssets = sandbox.metabrowser.ensureKindAssets;
    sandbox.metabrowser.ensureKindAssets = async () => {
      throw new Error("Failed to load asset: /static/plugin-sdk-views.js");
    };
    await internals.selectCommit(SHA_NO_ASSETS);
    await tick();
    sandbox.metabrowser.ensureKindAssets = ensureKindAssets;
    assertContains("refused diff assets: the commit is shown", previewHtml, "diff assets refused");
    assertEqual(
      "refused diff assets: the diff says it could not load",
      previewNode.querySelector(".git-commit-diff")?.textContent,
      "Could not load this commit's diff.",
    );

    // A served mirror: the commit view asks the page's controller for the fetch such a
    // commit waits for, and says how that ended.
    const mirrorStatus = (outcome) => ({
      subject: "git_revision",
      generation: 1,
      pin: SHA_A,
      ref: null,
      ref_name: null,
      refreshable: true,
      latest: null,
      ref_on_origin: null,
      last_fetch_at: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
      last_outcome: { operation: "refresh", outcome, at: new Date().toISOString() },
      refreshing: false,
      stale: false,
      pull_request: null,
      selection_state: null,
      selection_href: null,
    });
    const asked = [];
    let endFetch = null;
    // What the controller answers without waiting: inside the freshness window it asks
    // for nothing. Otherwise it says it is waiting and answers when the fetch ends.
    let insideWindow = false;
    freshnessController = {
      fetchMissing: (options) => {
        asked.push(options.retry === true ? "retry" : "own");
        if (insideWindow) {
          return Promise.resolve({
            status: mirrorStatus("succeeded"),
            error: null,
            fetched: false,
            waited: false,
          });
        }
        options.waiting?.();
        return new Promise((resolve) => {
          endFetch = resolve;
        });
      },
    };
    const fetched = (outcome) => ({
      status: mirrorStatus(outcome),
      error: null,
      fetched: true,
      waited: true,
    });
    const commitRequests = (revision) =>
      fetchRequests.filter((request) => request.url.startsWith(`/api/git/commit/${revision}`))
        .length;

    responses.set(`/api/git/commit/${SHA_UNFETCHED}`, notFound);
    const previewPane = document.getElementById("preview-pane");
    const priorView = document.createElement("div");
    priorView.textContent = "prior view";
    previewPane.replaceChildren(priorView);
    const selecting = internals.selectCommit(SHA_UNFETCHED);
    await Promise.resolve();
    assertEqual(
      "unfetched commit: the pane is busy while the commit is asked for",
      previewPane.getAttribute("aria-busy"),
      "true",
    );
    await selecting;
    await tick();
    assertEqual("unfetched commit: the page's own request is made", asked, ["own"]);
    assertContains("unfetched commit: says it is fetching", previewHtml, "Fetching this commit");
    assertEqual(
      "unfetched commit: pending is a status",
      previewNode.getAttribute("role"),
      "status",
    );
    assertEqual(
      "unfetched commit: the pending state has left the busy state",
      previewPane.getAttribute("aria-busy"),
      null,
    );

    endFetch(fetched("origin_unavailable"));
    await tick();
    await tick();
    assertContains(
      "unfetched commit: names the failed fetch",
      previewHtml,
      "Could not fetch this commit",
    );
    assertContains("unfetched commit: says why", previewHtml, "The origin could not be read.");
    assertEqual(
      "unfetched commit: the failure is an alert",
      previewNode.getAttribute("role"),
      "alert",
    );
    const retry = previewNode.querySelector(".git-commit-missing-retry");
    assertTrue("unfetched commit: offers the fetch again", retry !== null);
    assertEqual(
      "unfetched commit: the outbound link and Retry coexist",
      previewNode.querySelector("a")?.getAttribute("href"),
      `https://github.com/example/docs/commit/${SHA_UNFETCHED}`,
    );

    // Retry is the reader's click; this time the fetch brings the commit and it opens.
    retry.dispatch("click");
    await tick();
    assertEqual("unfetched commit: the click asks as a retry", asked, ["own", "retry"]);
    assertContains(
      "unfetched commit: retry says it is fetching",
      previewHtml,
      "Fetching this commit",
    );
    responses.set(`/api/git/commit/${SHA_UNFETCHED}`, {
      is_repo: true,
      commit: commit(SHA_UNFETCHED, [], "commit the fetch brought"),
      body: "",
      stats: { files_changed: 0, additions: 0, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    endFetch(fetched("succeeded"));
    await tick();
    await tick();
    assertContains("unfetched commit: opens once fetched", previewHtml, "commit the fetch brought");

    // Selecting it again reads the commit, not the remembered miss, and asks for nothing.
    await internals.selectCommit(SHA_A);
    await tick();
    await internals.selectCommit(SHA_UNFETCHED);
    await tick();
    assertContains(
      "unfetched commit: stays open on reselect",
      previewHtml,
      "commit the fetch brought",
    );
    assertEqual("unfetched commit: a found commit asks for no fetch", asked.length, 2);

    // A request that fails when the commit is asked for again after the fetch is a load
    // failure. It says nothing about the commit, so the view must not say "not found".
    const SHA_REFUSED = "6".repeat(40);
    responses.set(`/api/git/commit/${SHA_REFUSED}`, notFound);
    await internals.selectCommit(SHA_REFUSED);
    await tick();
    responses.set(`/api/git/commit/${SHA_REFUSED}`, {
      httpStatus: 409,
      body: { error: "the server now serves another revision", code: "pin_changed" },
    });
    endFetch(fetched("succeeded"));
    await tick();
    await tick();
    assertContains(
      "refused commit: a failed re-ask is a load failure",
      previewHtml,
      "Could not load this commit.",
    );
    assertNotContains(
      "refused commit: not called not found",
      previewHtml,
      "This commit was not found",
    );
    assertEqual("refused commit: state on the element", previewNode.dataset.state, "failed");

    // Inside the freshness window the controller asks for nothing: the view says the
    // commit is not in the mirror as fetched, offers Retry, and does not ask the commit
    // route a second time.
    const SHA_INSIDE = "7".repeat(40);
    insideWindow = true;
    responses.set(`/api/git/commit/${SHA_INSIDE}`, notFound);
    await internals.selectCommit(SHA_INSIDE);
    await tick();
    await tick();
    assertContains("inside the window: names the miss", previewHtml, "This commit was not found");
    assertContains("inside the window: says what it knows", previewHtml, "as last fetched");
    assertNotContains("inside the window: no fetch is claimed", previewHtml, "did not bring it");
    assertNotContains("inside the window: never said fetching", previewHtml, "Fetching");
    assertEqual("inside the window: the route is asked once", commitRequests(SHA_INSIDE), 1);
    assertTrue(
      "inside the window: offers Retry",
      previewNode.querySelector(".git-commit-missing-retry") !== null,
    );
    insideWindow = false;

    // A reader who goes elsewhere while the fetch runs keeps what they went to.
    responses.set(`/api/git/commit/${SHA_LEFT}`, notFound);
    await internals.selectCommit(SHA_LEFT);
    await tick();
    const fileClaim = sandbox.MetabrowserShell.claimPreview("file");
    sandbox.MetabrowserShell.renderPreviewHtml("<div>the reader moved on</div>", fileClaim);
    endFetch(fetched("succeeded"));
    await tick();
    await tick();
    assertContains("left commit: the newer preview stays", previewHtml, "the reader moved on");
    freshnessController = null;
    delete sandbox.metabrowser.repository;
  }

  // ── Kept comparisons ───────────────────────────────────────
  // A comparison named by a full commit ID cannot change, so a revisit mounts its diff
  // from the kept answer and asks for nothing. Any other name is asked for every time,
  // the bound is on bytes, a kept answer still waits on the pane's claim, and a clear
  // keeps nothing that was in flight when it ran.
  {
    internals.setStateForTests(internals.emptyState());
    internals.clearComparisonCache();
    const keyOf = internals.comparisonCacheKey;
    const kept = () => internals.comparisonCacheStats();
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    assertEqual(
      "kept: a full SHA-1 commit ID is a key",
      keyOf({ revision: SHA_A }),
      `revision=${SHA_A}`,
    );
    assertTrue("kept: a full SHA-256 commit ID is a key", keyOf({ revision: "ab".repeat(32) }));
    for (const name of [
      "HEAD",
      "main",
      "refs/heads/main",
      SHA_A.slice(0, 7),
      SHA_A.toUpperCase(),
      `${SHA_A}^`,
      "",
    ]) {
      assertEqual(
        `kept: ${JSON.stringify(name)} names what it points at now, so it is no key`,
        keyOf({ revision: name }),
        null,
      );
    }
    assertEqual(
      "kept: every option the request sends is in its key",
      keyOf({ revision: SHA_A, file: "a.txt" }),
      `file=a.txt&revision=${SHA_A}`,
    );

    const revisitA = "71".repeat(20);
    const revisitB = "72".repeat(20);
    for (const revision of [revisitA, revisitB]) {
      responses.set(`/api/git/commit/${revision}`, {
        is_repo: true,
        commit: commit(revision, [], `kept ${revision.slice(0, 2)}`),
        body: "",
        stats: { files_changed: 0, additions: 0, deletions: 0 },
        files: [],
        files_truncated: false,
      });
    }
    comparisonResponder = async (revision) => ({ comparison_id: revision, answer: {} });
    const askedBefore = comparisonFetches.length;
    await internals.selectCommit(revisitA);
    await tick();
    const firstAnswer = renderedDiffContexts.at(-1)?.raw;
    await internals.selectCommit(revisitB);
    await tick();
    await internals.selectCommit(revisitA);
    assertEqual(
      "kept: two commits and a revisit ask for two comparisons",
      comparisonFetches.length,
      askedBefore + 2,
    );
    assertEqual("kept: the revisit mounts its commit", renderedDiffRevisions.at(-1), revisitA);
    assertTrue(
      "kept: the revisit mounts the answer kept for it",
      renderedDiffContexts.at(-1)?.raw === firstAnswer && firstAnswer !== undefined,
    );
    assertContains("kept: the revisit shows its commit", previewHtml, "kept 71");

    const symbolicBefore = comparisonFetches.length;
    await internals.beginDiffPreparation("HEAD", null).comparison;
    await internals.beginDiffPreparation("HEAD", null).comparison;
    assertEqual("kept: HEAD is asked for every time", comparisonFetches.length, symbolicBefore + 2);
    assertEqual(
      "kept: nothing is kept for HEAD",
      kept().keys.some((key) => key.includes("HEAD")),
      false,
    );

    // A kept answer resolves at once, but the claim still decides what is shown: a file
    // taking the pane while the diff renderer loads leaves the file on screen.
    const originalAssets = sandbox.metabrowser.ensureKindAssets;
    /** @type {() => void} */
    let releaseAssets = () => {};
    sandbox.metabrowser.ensureKindAssets = () =>
      new Promise((resolve) => {
        releaseAssets = () => resolve(undefined);
      });
    const mountsBefore = renderedDiffRevisions.length;
    const askedBeforeSuperseded = comparisonFetches.length;
    const superseded = internals.selectCommit(revisitB);
    for (let turn = 0; turn < 4; turn += 1) {
      await tick();
    }
    const fileClaim = sandbox.MetabrowserShell.claimPreview("file");
    sandbox.MetabrowserShell.renderPreviewHtml("<div>a file took the pane</div>", fileClaim);
    releaseAssets();
    await superseded;
    sandbox.metabrowser.ensureKindAssets = originalAssets;
    assertEqual(
      "kept: a superseded selection mounts no diff",
      renderedDiffRevisions.length,
      mountsBefore,
    );
    assertContains("kept: the newer owner's pane stays", previewHtml, "a file took the pane");
    assertEqual(
      "kept: the superseded selection asked for nothing",
      comparisonFetches.length,
      askedBeforeSuperseded,
    );

    // The bound is bytes. Four answers of about 930 bytes fit in 4,000; a fifth evicts the
    // least recently used, which a read refreshes; one over a quarter is shown, not kept.
    internals.clearComparisonCache();
    const padded = new Map();
    comparisonResponder = async (revision) => ({
      comparison_id: "x",
      padding: "p".repeat(padded.get(revision) ?? 0),
    });
    const sized = [1, 2, 3, 4, 5, 6].map((index) => `8${index}`.repeat(20));
    for (const revision of sized) {
      padded.set(revision, 900);
    }
    const large = "89".repeat(20);
    padded.set(large, 1200);
    // Sizing an answer serializes it, so it waits for the task after the one that hands the
    // answer to the diff (review B of #368, B3).
    await internals.beginDiffPreparation(sized[0], null).comparison;
    assertEqual("kept: an answer is not sized in the task that delivers it", kept().entries, 0);
    await tick();
    assertEqual("kept: it is kept in the next task", kept().entries, 1);
    for (const revision of sized.slice(0, 4)) {
      await internals.beginDiffPreparation(revision, null).comparison;
      await tick();
    }
    assertEqual("kept: four answers fit", kept().entries, 4);
    assertTrue("kept: their bytes are counted", kept().bytes > 3600 && kept().bytes <= 4000);
    const readBefore = comparisonFetches.length;
    await internals.beginDiffPreparation(sized[0], null).comparison;
    await tick();
    assertEqual("kept: a kept answer is read, not asked for", comparisonFetches.length, readBefore);
    await internals.beginDiffPreparation(sized[4], null).comparison;
    await tick();
    assertEqual("kept: a fifth answer keeps the bound", kept().entries, 4);
    assertTrue(
      "kept: the least recently used answer is the one evicted",
      !kept().keys.includes(`revision=${sized[1]}`) && kept().keys.includes(`revision=${sized[0]}`),
      JSON.stringify(kept().keys),
    );
    assertTrue("kept: the total stays within the bound", kept().bytes <= 4000);
    const largeBefore = comparisonFetches.length;
    await internals.beginDiffPreparation(large, null).comparison;
    await tick();
    await internals.beginDiffPreparation(large, null).comparison;
    await tick();
    assertEqual(
      "kept: an answer over a quarter of the bound is asked for each time",
      comparisonFetches.length,
      largeBefore + 2,
    );
    assertEqual("kept: and it pushes nothing out", kept().entries, 4);

    // A failed request keeps nothing.
    comparisonResponder = () => Promise.reject(new Error("comparison failed"));
    const failedRevision = "8a".repeat(20);
    const failed = internals.beginDiffPreparation(failedRevision, null).comparison;
    await failed?.catch(() => {});
    comparisonResponder = async (revision) => ({ comparison_id: revision });
    const afterFailure = comparisonFetches.length;
    await internals.beginDiffPreparation(failedRevision, null).comparison;
    await tick();
    assertEqual(
      "kept: a failed request is asked for again",
      comparisonFetches.length,
      afterFailure + 1,
    );

    // Teardown forgets every kept answer, and one that was in flight when it ran is not
    // kept when it lands.
    /** @type {(value: unknown) => void} */
    let land = () => {};
    comparisonResponder = () =>
      new Promise((resolve) => {
        land = resolve;
      });
    const inFlight = "8b".repeat(20);
    const landing = internals.beginDiffPreparation(inFlight, null).comparison;
    internals.teardown();
    assertEqual("kept: teardown forgets every answer", kept().entries, 0);
    land({ comparison_id: inFlight });
    await landing;
    assertEqual("kept: an answer requested before teardown is not kept", kept().entries, 0);
    comparisonResponder = async (revision) => ({ comparison_id: revision });
  }

  // ── A commit as a link's card names it ─────────────────────
  //
  // `commitSummary` answers from the panel's own detail cache, its reads on their way, and
  // its missing set, so a rest on a link to a commit, a hover on its row, and a click share
  // one request, and a commit the repository lacks is asked for once. `prefetchCommit`
  // prepares a commit as a rest on its row does, never one the repository lacks, and never
  // in place of work still on its way.
  {
    internals.teardown();
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const PRESENT = "7a".repeat(20);
    const SHARED = "7b".repeat(20);
    const MISSING = "7c".repeat(20);
    const LATE = "7d".repeat(20);
    const BUSY = "7e".repeat(20);
    const WAITING = "7f".repeat(20);
    const COMMITTED_AT = 1_795_176_000;
    const reads = (revision) =>
      fetchRequests.filter((request) => request.url === `/api/git/commit/${revision}`).length;
    const comparisonsOf = (revision) =>
      comparisonFetches.filter((request) => request.params.revision === revision);
    const detailOf = (revision, subject) => ({
      is_repo: true,
      commit: {
        ...commit(revision, [], subject),
        author: { name: "Ada Author", email: "ada@example.invalid" },
        committed_at: COMMITTED_AT,
      },
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 0 },
      files: [],
      files_truncated: false,
    });
    /** A read that answers when the test says so. */
    const heldDetail = (revision, subject) => {
      const held = { answer: () => {} };
      responses.set(
        `/api/git/commit/${revision}`,
        () =>
          new Promise((resolve) => {
            held.answer = () => resolve(detailOf(revision, subject));
          }),
      );
      return held;
    };
    responses.set(`/api/git/commit/${PRESENT}`, detailOf(PRESENT, "docs: write the guide"));
    responses.set(`/api/git/commit/${MISSING}`, {
      httpStatus: 404,
      body: { error: "unknown revision", code: "commit_not_found" },
    });

    assertEqual(
      "commit summary: a commit's subject, author, and commit time",
      await panel.commitSummary(PRESENT),
      {
        subject: "docs: write the guide",
        author: "Ada Author",
        committedAt: COMMITTED_AT,
        missing: false,
      },
    );
    await internals.fetchCommitDetail(PRESENT);
    await panel.commitSummary(PRESENT);
    assertEqual(
      "commit summary: the panel's own read and a second summary are served by the first read",
      reads(PRESENT),
      1,
    );

    const shared = heldDetail(SHARED, "a hovered row");
    const hovered = internals.fetchCommitDetail(SHARED);
    const summarized = panel.commitSummary(SHARED);
    shared.answer();
    await hovered;
    assertEqual(
      "commit summary: joins the read a hover has on its way",
      (await summarized)?.subject,
      "a hovered row",
    );
    assertEqual("commit summary: one request serves the hover and the card", reads(SHARED), 1);

    assertEqual(
      "commit summary: a commit the repository lacks is missing",
      await panel.commitSummary(MISSING),
      { subject: null, author: null, committedAt: null, missing: true },
    );
    assertEqual(
      "commit summary: and missing again",
      (await panel.commitSummary(MISSING))?.missing,
      true,
    );
    await panel.prefetchCommit(MISSING);
    assertEqual("commit summary: a missing commit is never asked for twice", reads(MISSING), 1);
    assertEqual(
      "commit prefetch: a missing commit's comparison is never asked for",
      comparisonsOf(MISSING).length,
      0,
    );

    const beforeShort = fetchRequests.length;
    assertEqual(
      "commit summary: a ref is not a commit ID",
      await panel.commitSummary("HEAD"),
      null,
    );
    assertEqual(
      "commit summary: nor is an abbreviated one",
      await panel.commitSummary(PRESENT.slice(0, 12)),
      null,
    );
    await panel.prefetchCommit("HEAD");
    assertEqual("commit summary: neither is read", fetchRequests.length, beforeShort);

    // What the panel holds now, with no read, which a card says as the pointer arrives: a
    // commit's kept detail, that the repository lacks one, and nothing before a read lands.
    const late = heldDetail(LATE, "an answer after the card's first rest");
    const beforeKept = fetchRequests.length;
    assertEqual("kept summary: nothing before a read", panel.keptCommitSummary(LATE), null);
    assertEqual("kept summary: which reads nothing", fetchRequests.length, beforeKept);
    const waiting = panel.commitSummary(LATE);
    await tick();
    assertEqual(
      "kept summary: nor while the read is on its way",
      panel.keptCommitSummary(LATE),
      null,
    );
    late.answer();
    await waiting;
    assertEqual(
      "kept summary: the read's answer once it has landed",
      panel.keptCommitSummary(LATE)?.subject,
      "an answer after the card's first rest",
    );
    assertEqual(
      "kept summary: and the next summary asks nothing more",
      [(await panel.commitSummary(LATE))?.subject, reads(LATE)],
      ["an answer after the card's first rest", 1],
    );
    assertEqual(
      "kept summary: a commit the repository lacks",
      panel.keptCommitSummary(MISSING)?.missing,
      true,
    );

    // A rest on a link prepares the commit as a hover on its row does, sharing the detail the
    // card read, and the click that follows takes that preparation.
    const kindsBefore = ensuredKinds.length;
    await panel.prefetchCommit(PRESENT);
    assertEqual(
      "commit prefetch: asks for the commit's comparison",
      comparisonsOf(PRESENT).length,
      1,
    );
    assertTrue(
      "commit prefetch: and loads the diff plugin",
      ensuredKinds.slice(kindsBefore).includes("diff"),
    );
    assertEqual("commit prefetch: reads no detail the card already read", reads(PRESENT), 1);
    const clicked = internals.prepareRevision(PRESENT, false);
    assertEqual(
      "commit prefetch: the click takes the prepared revision",
      clicked?.revision,
      PRESENT,
    );
    assertEqual("commit prefetch: and asks for nothing again", comparisonsOf(PRESENT).length, 1);
    responses.set(`/api/git/commit/${BUSY}`, detailOf(BUSY, "beside a selection"));
    await panel.prefetchCommit(BUSY);
    assertEqual("commit prefetch: a selected commit keeps the slot", comparisonsOf(BUSY).length, 0);

    // Work still on its way keeps the slot: a rest on a link aborts no request.
    internals.teardown();
    /** @type {() => void} */
    let finishComparison = () => {};
    comparisonResponder = () =>
      new Promise((resolve) => {
        finishComparison = () => resolve({ comparison_id: WAITING });
      });
    responses.set(`/api/git/commit/${WAITING}`, detailOf(WAITING, "a hover's preparation"));
    const hover = internals.prepareRevision(WAITING, true);
    await hover?.detail;
    const hoverComparison = comparisonsOf(WAITING)[0];
    responses.set(`/api/git/commit/${BUSY}`, detailOf(BUSY, "beside a hover"));
    await panel.prefetchCommit(BUSY);
    assertTrue(
      "commit prefetch: leaves a hover's comparison on its way",
      hoverComparison !== undefined && hoverComparison.signal?.aborted !== true,
    );
    assertEqual(
      "commit prefetch: and prepares nothing in its place",
      comparisonsOf(BUSY).length,
      0,
    );
    finishComparison();
    await hover?.comparison;
    await tick();
    assertTrue("commit prefetch: the hover's preparation has settled", hover?.settled === true);
    comparisonResponder = async (revision) => ({ comparison_id: revision });
    await panel.prefetchCommit(BUSY);
    assertEqual("commit prefetch: a settled preparation gives way", comparisonsOf(BUSY).length, 1);

    // The panel's cache is what a card says: once the panel lets go of what it knew, as its
    // Refresh and a fetch let go of the commits it knew are missing, a summary reads again.
    internals.teardown();
    assertEqual(
      "kept summary: nothing once the panel lets go of what it knew",
      [panel.keptCommitSummary(MISSING), panel.keptCommitSummary(LATE)],
      [null, null],
    );
    await panel.commitSummary(MISSING);
    assertEqual("commit summary: then a missing commit is asked for again", reads(MISSING), 2);
    responses.set(
      `/api/git/commit/${LATE}`,
      detailOf(LATE, "an answer after the card's first rest"),
    );
    await panel.commitSummary(LATE);
    assertEqual("commit summary: and so is a kept one", reads(LATE), 2);
    internals.teardown();
  }

  // ── First Commits open reuses init()'s repoInfo and runs refs/log/summary in parallel ──
  {
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const HEAD_SHA = "e1".repeat(20);
    const PREV_SHA = "e2".repeat(20);
    internals.teardown();
    responses.clear();
    let releaseRefs = () => {};
    const refsHeld = new Promise((resolve) => {
      releaseRefs = resolve;
    });
    let refsAsked = false;
    let logAsked = false;
    let summaryAsked = false;
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: HEAD_SHA, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", async () => {
      refsAsked = true;
      await refsHeld;
      return {
        is_repo: true,
        refs: [{ id: "refs/heads/other", name: "other", kind: "branch", is_head: true }],
      };
    });
    responses.set("/api/git/log", () => {
      logAsked = true;
      return historyPage(
        0,
        [
          commit(HEAD_SHA, [PREV_SHA], "parallel head", [
            { id: "refs/heads/other", name: "other", kind: "branch", is_head: true },
          ]),
          commit(PREV_SHA, [], "parallel prev"),
        ],
        2,
        HEAD_SHA,
      );
    });
    responses.set("/api/git/summary", () => {
      summaryAsked = true;
      return { is_repo: true, commit_count: 2, first_commit_at: 1700000000 };
    });
    const repoCountBeforeInit = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/repo"),
    ).length;
    await panel.init();
    const repoCountAfterInit = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/repo"),
    ).length;
    assertEqual(
      "parallel: init reads /api/git/repo once",
      repoCountAfterInit,
      repoCountBeforeInit + 1,
    );
    registeredPanel.onShow();
    await tick();
    await tick();
    const repoCountAfterFirstShow = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/repo"),
    ).length;
    assertEqual(
      "parallel: first show reuses init() repoInfo without duplicate /api/git/repo",
      repoCountAfterFirstShow,
      repoCountAfterInit,
    );
    assertTrue(
      "parallel: refs, log, and summary all launch in parallel",
      refsAsked && logAsked && summaryAsked,
    );
    assertEqual(
      "parallel: log rows paint before refs resolves",
      document.getElementById("tab-git").querySelectorAll(".git-graph-row").length,
      2,
    );
    const rowBeforeLateRefs = document
      .getElementById("tab-git")
      .querySelector('.git-graph-row[data-ordinal="0"]');
    releaseRefs();
    await tick();
    await tick();
    const rowAfterLateRefs = document
      .getElementById("tab-git")
      .querySelector('.git-graph-row[data-ordinal="0"]');
    assertTrue(
      "parallel: late refs with changed refColors repaints mounted rows",
      rowAfterLateRefs !== null && rowAfterLateRefs !== rowBeforeLateRefs,
    );
    // Explicit Refresh still forces a fresh /api/git/repo read.
    const repoCountBeforeRefresh = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/repo"),
    ).length;
    await panel.refresh();
    const repoCountAfterRefresh = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/repo"),
    ).length;
    assertEqual(
      "parallel: explicit refresh forces a fresh /api/git/repo",
      repoCountAfterRefresh,
      repoCountBeforeRefresh + 1,
    );
    internals.teardown();
  }

  // ── Diff sub-modules preload in parallel with comparison ───
  {
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const PRELOAD_SHA = "e3".repeat(20);
    const preloadedTargets = [];
    const originalGetRegisteredView = sandbox.metabrowser.getRegisteredView;
    const originalComparisonResponder = comparisonResponder;
    let releaseComp = () => {};
    comparisonResponder = () =>
      new Promise((resolve) => {
        releaseComp = () => resolve({ comparison_id: PRELOAD_SHA });
      });
    sandbox.metabrowser.getRegisteredView = (kind, view) => {
      const base = originalGetRegisteredView(kind, view);
      if (!base) {
        return null;
      }
      return {
        ...base,
        preloadChanges: (target) => preloadedTargets.push(target),
      };
    };
    const prep = internals.beginDiffPreparation(PRELOAD_SHA, null);
    await prep.assets;
    await tick();
    assertEqual("diff preload: sub-modules preload before comparison finishes", preloadedTargets, [
      { revision: PRELOAD_SHA },
    ]);
    releaseComp();
    await prep.comparison;
    sandbox.metabrowser.getRegisteredView = originalGetRegisteredView;
    comparisonResponder = originalComparisonResponder;
  }

  // ── Client idle warm-up via sdk.whenIdle + H131 transient failure retry ──
  {
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const WARM_SHA = "e4".repeat(20);
    const WARM_PREV = "e5".repeat(20);
    const container = document.getElementById("tab-git");
    container.style.display = "none";
    const scheduledIdle = [];
    let canceledIdle = 0;
    sandbox.metabrowser.whenIdle = (callback, options) => {
      const entry = { callback, options, canceled: false };
      scheduledIdle.push(entry);
      return () => {
        if (!entry.canceled) {
          entry.canceled = true;
          canceledIdle += 1;
        }
      };
    };
    responses.clear();
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: WARM_SHA, detached: false, unborn: false },
    });
    responses.set("/api/git/refs", {
      is_repo: true,
      refs: [{ id: "refs/heads/main", name: "main", kind: "branch", is_head: true }],
    });
    responses.set("/api/git/summary", {
      is_repo: true,
      commit_count: 2,
      first_commit_at: 1700000000,
    });
    responses.set("/api/git/log", () =>
      historyPage(
        0,
        [commit(WARM_SHA, [WARM_PREV], "warmed head"), commit(WARM_PREV, [], "warmed prev")],
        2,
        WARM_SHA,
      ),
    );
    responses.set(`/api/git/commit/${WARM_SHA}`, {
      is_repo: true,
      commit: commit(WARM_SHA, [WARM_PREV], "warmed head"),
      body: "",
      stats: { files_changed: 1, additions: 1, deletions: 0 },
      files: [],
      files_truncated: false,
    });

    // H131 transient failure retry: idle warmup hits a transient diff-asset failure; a
    // subsequent real click must retry ensureKindAssets("diff") and succeed cleanly.
    const originalEnsureKindAssets = sandbox.metabrowser.ensureKindAssets;
    let diffAssetAttempts = 0;
    sandbox.metabrowser.ensureKindAssets = async (kind) => {
      diffAssetAttempts += 1;
      if (diffAssetAttempts === 1) {
        throw new Error("transient network error");
      }
      return originalEnsureKindAssets(kind);
    };
    await panel.init();
    assertEqual("idle warmup: scheduled via sdk.whenIdle", scheduledIdle.length, 1);
    assertEqual("idle warmup: uses 2000ms timeout", scheduledIdle[0].options, { timeout: 2000 });
    const logBeforeIdle = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/log"),
    ).length;
    const sizeBeforeIdle = sizeRequests.length;
    scheduledIdle[0].callback();
    await tick();
    await tick();
    const logAfterIdle = fetchRequests.filter((r) =>
      String(r.url).startsWith("/api/git/log"),
    ).length;
    assertEqual("idle warmup: warmed page 0 while hidden", logAfterIdle, logBeforeIdle + 1);
    assertEqual(
      "idle warmup: warmed summary while hidden",
      internals.stateForTests().summary?.commitCount,
      2,
    );
    assertTrue(
      "idle warmup: warmed HEAD commit size while hidden",
      sizeRequests.slice(sizeBeforeIdle).includes(WARM_SHA),
    );
    assertEqual("idle warmup H131: attempted diff assets once during idle", diffAssetAttempts, 1);

    // Now open Commits and select WARM_SHA: rows mount immediately without re-fetching log,
    // and selectCommit retries diff assets cleanly after the transient idle failure.
    container.style.display = "";
    registeredPanel.onShow();
    await tick();
    await tick();
    assertEqual(
      "idle warmup: opening Commits paints warmed rows with no extra /api/git/log",
      fetchRequests.filter((r) => String(r.url).startsWith("/api/git/log")).length,
      logAfterIdle,
    );
    assertEqual(
      "idle warmup: warmed rows mounted in DOM",
      container.querySelectorAll(".git-graph-row").length,
      2,
    );
    await internals.selectCommit(WARM_SHA);
    assertEqual(
      "idle warmup H131: real click retries diff assets cleanly after transient failure",
      diffAssetAttempts,
      2,
    );

    // Opening Commits before idle fires cancels the pending idle callback.
    internals.teardown();
    container.style.display = "none";
    const canceledBefore = canceledIdle;
    await panel.init();
    assertEqual("idle cancel: scheduled on new init", scheduledIdle.length, 2);
    container.style.display = "";
    registeredPanel.onShow();
    await tick();
    assertEqual(
      "idle cancel: opening Commits cancels pending idle work",
      canceledIdle,
      canceledBefore + 1,
    );

    sandbox.metabrowser.ensureKindAssets = originalEnsureKindAssets;
    delete sandbox.metabrowser.whenIdle;
    delete container.style.display;
    internals.teardown();
  }

  // ── onTreeScroll rAF throttling + commit row DOM recycling ──
  {
    const container = document.getElementById("tab-git");
    const scroller = document.register("tree-content", document.createElement("div"));
    const total = 10;
    const revisions = Array.from({ length: total }, (_v, i) =>
      (i + 9500).toString(16).padStart(40, "0"),
    );
    const commits = revisions.map((rev, i) =>
      commit(rev, i + 1 < total ? [revisions[i + 1]] : [], `scroll row ${i}`),
    );
    responses.clear();
    responses.set("/api/git/repo", {
      is_repo: true,
      root: "",
      head: { ref: "refs/heads/main", revision: revisions[0], detached: false, unborn: false },
    });
    responses.set("/api/git/refs", { is_repo: true, refs: [] });
    responses.set("/api/git/summary", { is_repo: true, commit_count: total });
    responses.set("/api/git/log", () => historyPage(0, commits, total, revisions[0]));

    const rafQueue = [];
    let rafId = 0;
    const canceledRafIds = [];
    const previousRaf = sandbox.requestAnimationFrame;
    const previousCancelRaf = sandbox.cancelAnimationFrame;
    sandbox.requestAnimationFrame = (cb) => {
      rafId += 1;
      rafQueue.push({ id: rafId, cb });
      return rafId;
    };
    sandbox.cancelAnimationFrame = (id) => {
      canceledRafIds.push(id);
      const index = rafQueue.findIndex((item) => item.id === id);
      if (index >= 0) {
        rafQueue.splice(index, 1);
      }
    };

    const rowReleases = [];
    const originalMountRefMenus = sandbox.metabrowser.mountRefMenus;
    sandbox.metabrowser.mountRefMenus = (rowEl, itemEl) => {
      const release = originalMountRefMenus(rowEl, itemEl);
      const rev = rowEl.dataset.revision;
      return () => {
        rowReleases.push(rev);
        release();
      };
    };

    await panel.init();
    scroller.clientHeight = 44; // 2 visible rows (+1 overscan = 3 rows initially)
    scroller.scrollTop = 0;
    const st = internals.emptyState();
    st.headRevision = revisions[0];
    st.headRef = "refs/heads/main";
    st.pageCache.put({
      page: 0,
      startOrdinal: 0,
      commits,
      checkpoint: {
        version: 1,
        priorSwimlanes: [],
        colorIndex: -1,
        headRevision: revisions[0],
        scopeFingerprint: "scroll-scope",
      },
      pageCursor: "page-0",
      nextCursor: null,
      previousCursor: null,
    });
    st.rowCount = total;
    st.virtualWindow.setRowCount(total);
    st.scopeFingerprint = "scroll-scope";
    internals.setStateForTests(st);
    internals.renderPanel();

    const rowByOrdinal = (ord) => container.querySelector(`.git-graph-row[data-ordinal="${ord}"]`);
    const before0 = rowByOrdinal(0);
    const before1 = rowByOrdinal(1);
    const before2 = rowByOrdinal(2);
    assertTrue(
      "scroll recycle: initial window mounts rows 0..2",
      Boolean(before0 && before1 && before2),
    );

    // Rapid scroll events within one frame coalesce into a single rAF callback.
    scroller.scrollTop = 10;
    scroller.dispatch("scroll");
    scroller.scrollTop = 22;
    scroller.dispatch("scroll");
    scroller.scrollTop = 22;
    scroller.dispatch("scroll");
    assertEqual("scroll rAF: multiple scroll events schedule one frame", rafQueue.length, 1);

    // Flush the frame: window shifts from [0, 3) to [1, 4) — rows 1 and 2 must be recycled in place!
    const releasesBeforeShift = rowReleases.length;
    rafQueue.shift().cb();
    assertEqual("scroll recycle: exited row 0 was removed", rowByOrdinal(0), null);
    assertTrue("scroll recycle: row 1 kept its exact DOM node", rowByOrdinal(1) === before1);
    assertTrue("scroll recycle: row 2 kept its exact DOM node", rowByOrdinal(2) === before2);
    assertTrue("scroll recycle: newly entered row 3 mounted", rowByOrdinal(3) !== null);
    assertEqual(
      "scroll recycle: only exited row 0 released its copy controls",
      rowReleases.slice(releasesBeforeShift),
      [revisions[0]],
    );

    // Teardown cancels any pending rAF cleanly.
    scroller.scrollTop = 66;
    scroller.dispatch("scroll");
    assertEqual("scroll rAF: pending frame queued before teardown", rafQueue.length, 1);
    const pendingId = rafQueue[0].id;
    internals.teardown();
    assertTrue("scroll rAF: teardown cancels pending frame", canceledRafIds.includes(pendingId));

    sandbox.metabrowser.mountRefMenus = originalMountRefMenus;
    sandbox.requestAnimationFrame = previousRaf;
    sandbox.cancelAnimationFrame = previousCancelRaf;
    document.byId.delete("tree-content");
    scroller.remove();
    delete container.clientHeight;
    container.scrollTop = 0;
  }

  // Offline GitHub contributor identity enrichment via `commit.author.contributor_id`
  // (`mb-1flp`): strictly offline read-only `GET /api/plugin/github/contributors` (zero
  // `POST` refresh calls, zero requests on non-GitHub repos, zero raw email leakage, and
  // graceful local-Git fallback when unattributed or offline).
  {
    const SHA_ALICE = "a1".repeat(20);
    const SHA_UNLINKED = "b2".repeat(20);
    const ghRequests = [];
    const origFetch = sandbox.fetch;
    const origRepoCtx = sandbox.METABROWSER_REPOSITORY_CONTEXT;
    const aliceCommit = {
      id: SHA_ALICE,
      short_id: SHA_ALICE.slice(0, 7),
      parent_ids: [],
      author: {
        name: "alice-laptop",
        email: "secret-alice@private.example",
        contributor_id: "git:aaaaaaaaaaaa",
      },
      authored_at: 1700000000,
      committed_at: 1700000000,
      subject: "feat: normalize commit author",
      refs: [],
    };
    const unlinkedCommit = {
      id: SHA_UNLINKED,
      short_id: SHA_UNLINKED.slice(0, 7),
      parent_ids: [SHA_ALICE],
      author: {
        name: "Local Maintainer",
        contributor_id: "git:999999999999",
      },
      authored_at: 1700000100,
      committed_at: 1700000100,
      subject: "chore: local commit",
      refs: [],
    };

    try {
      // 1. Non-GitHub repository makes ZERO `/api/plugin/github/contributors` requests.
      sandbox.METABROWSER_REPOSITORY_CONTEXT = null;
      internals.resetContributorIdentities();
      sandbox.fetch = async (url, init = {}) => {
        const u = String(url);
        if (u.includes("/api/plugin/github/")) {
          ghRequests.push(`${init.method ?? "GET"} ${u}`);
        }
        return origFetch(url, init);
      };
      await internals.loadContributorIdentities();
      assertEqual(
        "contributor identity: non-GitHub repo makes zero GitHub requests",
        ghRequests.length,
        0,
      );
      assertEqual(
        "contributor identity: non-GitHub falls back to local Git author name",
        internals.resolveCommitAuthor(aliceCommit).name,
        "alice-laptop",
      );

      // 2. GitHub repository issues ONE strictly offline GET (0 POSTs) and honors `attributions_by_git_id`
      //    precedence over `attributions_by_oid`.
      sandbox.METABROWSER_REPOSITORY_CONTEXT = {
        host: "github.com",
        owner: "octo",
        name: "demo",
        served_prefix: "",
        branch: "main",
        revision: SHA_UNLINKED,
      };
      sandbox.fetch = async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        if (u.includes("/api/plugin/github/")) {
          ghRequests.push(`${method} ${u}`);
          if (u === "/api/plugin/github/contributors" && method === "GET") {
            return {
              ok: true,
              status: 200,
              json: async () => ({
                state: "current",
                attributions_by_git_id: { "git:aaaaaaaaaaaa": "OctoAlice" },
                attributions_by_oid: { [SHA_ALICE]: "StaleOidUser" },
                profiles: {
                  OctoAlice: {
                    login: "OctoAlice",
                    name: "Alice Octocat",
                    avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
                  },
                  StaleOidUser: {
                    login: "StaleOidUser",
                    name: "Stale Name",
                    avatar_url: "https://avatars.githubusercontent.com/u/99?s=40",
                  },
                },
              }),
            };
          }
          throw new Error(`Unexpected GitHub call: ${method} ${u}`);
        }
        return origFetch(url, init);
      };

      await internals.loadContributorIdentities();
      await internals.loadContributorIdentities();
      assertEqual(
        "contributor identity: GitHub repo issues exactly one offline GET and zero POSTs",
        ghRequests,
        ["GET /api/plugin/github/contributors"],
      );
      assertEqual(
        "contributor identity: contributor_id alias beats oid attribution",
        internals.resolveCommitAuthor(aliceCommit),
        {
          name: "Alice Octocat",
          login: "OctoAlice",
          avatarUrl: "https://avatars.githubusercontent.com/u/1?s=40",
        },
      );
      assertEqual(
        "contributor identity: unattributed commit falls back gracefully to local Git author",
        internals.resolveCommitAuthor(unlinkedCommit),
        { name: "Local Maintainer", login: null, avatarUrl: null },
      );

      // 3. Commits list row, compact hover tooltip, commitSummary, and commit detail byline all
      //    display canonical GitHub identity with zero raw email leakage.
      const st = internals.emptyState();
      st.headRevision = SHA_UNLINKED;
      internals.setStateForTests(st);
      internals.appendPage([unlinkedCommit, aliceCommit], null, {
        is_repo: true,
        page: 0,
        scope_fingerprint: "gh-identity-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: SHA_UNLINKED,
          scope_fingerprint: "gh-identity-fp",
        },
      });
      internals.renderPanel();
      const aliceRowEl = document
        .getElementById("tab-git")
        ?.querySelector(`.git-graph-row[data-revision="${SHA_ALICE}"]`);
      const aliceRowIdentity = aliceRowEl?.querySelector(".git-graph-meta > .actor-identity");
      assertEqual(
        "contributor identity: Commits list row renders icon-only author identity (no .actor-name)",
        {
          iconOnly: aliceRowIdentity?.classList.contains("actor-identity-icon-only") ?? false,
          role: aliceRowIdentity?.getAttribute("role") ?? null,
          ariaLabel: aliceRowIdentity?.getAttribute("aria-label") ?? null,
          title: aliceRowIdentity?.getAttribute("title") ?? null,
          tip: aliceRowIdentity?.getAttribute("data-tip-text") ?? null,
          actorName: aliceRowEl?.querySelector(".actor-name") ?? null,
          avatarSrc:
            aliceRowIdentity?.querySelector("img.actor-avatar-image")?.getAttribute("src") ?? null,
          hasAge: Boolean(aliceRowEl?.querySelector(".git-graph-age")?.textContent),
        },
        {
          iconOnly: true,
          role: "img",
          ariaLabel: "Alice Octocat",
          title: null,
          tip: null,
          actorName: null,
          avatarSrc: "https://avatars.githubusercontent.com/u/1?s=40",
          hasAge: true,
        },
      );
      const unlinkedRowEl = document
        .getElementById("tab-git")
        ?.querySelector(`.git-graph-row[data-revision="${SHA_UNLINKED}"]`);
      const unlinkedIdentity = unlinkedRowEl?.querySelector(".git-graph-meta > .actor-identity");
      assertEqual(
        "contributor identity: unattributed Commits list row renders icon-only glyph with accessible local name",
        {
          iconOnly: unlinkedIdentity?.classList.contains("actor-identity-icon-only") ?? false,
          ariaLabel: unlinkedIdentity?.getAttribute("aria-label") ?? null,
          actorName: unlinkedRowEl?.querySelector(".actor-name") ?? null,
          avatarImg: unlinkedIdentity?.querySelector("img") ?? null,
          hasGlyph: (unlinkedIdentity?.querySelector(".actor-avatar")?.innerHTML ?? "").includes(
            "<svg",
          ),
        },
        {
          iconOnly: true,
          ariaLabel: "Local Maintainer",
          actorName: null,
          avatarImg: null,
          hasGlyph: true,
        },
      );
      assertNotContains(
        "contributor identity: Commits list row never leaks raw email",
        aliceRowEl?.innerHTML ?? "",
        "secret-alice@private.example",
      );

      const aliceDetail = {
        is_repo: true,
        commit: aliceCommit,
        body: "",
        stats: { files_changed: 1, additions: 2, deletions: 0 },
        files: [],
        files_truncated: false,
      };
      const tooltipHtml = internals.renderCommitTooltip(aliceDetail);
      assertContains(
        "contributor identity: hover tooltip shows canonical GitHub display name",
        tooltipHtml,
        "Alice Octocat",
      );
      assertNotContains(
        "contributor identity: hover tooltip never leaks raw email",
        tooltipHtml,
        "secret-alice@private.example",
      );

      responses.set(`/api/git/commit/${SHA_ALICE}`, aliceDetail);
      const linkSummary = await panel.commitSummary(SHA_ALICE);
      assertEqual(
        "contributor identity: commitSummary returns canonical GitHub display name",
        linkSummary?.author,
        "Alice Octocat",
      );

      await internals.selectCommit(SHA_ALICE);
      const detailByline = document
        .getElementById("preview-pane")
        ?.querySelector(".git-commit-byline");
      assertEqual(
        "contributor identity: commit detail byline renders canonical display name",
        detailByline?.querySelector(".git-commit-author")?.textContent ?? null,
        "Alice Octocat",
      );
      assertEqual(
        "contributor identity: commit detail byline renders avatar img from cached profile",
        detailByline?.querySelector("img")?.getAttribute("src") ?? null,
        "https://avatars.githubusercontent.com/u/1?s=40",
      );
      assertEqual(
        "contributor identity: commit detail byline renders muted @login handle",
        detailByline?.querySelector(".git-commit-author-login")?.textContent ?? null,
        "@OctoAlice",
      );
      assertNotContains(
        "contributor identity: commit detail page never leaks raw email",
        previewHtml,
        "secret-alice@private.example",
      );

      // 4. `teardown()` clears cached GitHub contributor identities cleanly.
      internals.teardown();
      assertEqual(
        "contributor identity: teardown clears cached attributions",
        internals.resolveCommitAuthor(aliceCommit).name,
        "alice-laptop",
      );

      // 5. Cold empty GET (`state: "absent"`, empty maps) must NOT permanently latch `loaded = true`:
      //    a subsequent call revalidates with `If-None-Match`, handles `304`, and repaints rows +
      //    mounted commit detail byline automatically once hydration returns canonical identities.
      const coldHeadersSeen = [];
      let coldStep = 0;
      sandbox.fetch = async (url, init = {}) => {
        const u = String(url);
        const method = init.method ?? "GET";
        if (u === "/api/plugin/github/contributors" && method === "GET") {
          coldStep += 1;
          coldHeadersSeen.push(init.headers?.["If-None-Match"] ?? null);
          if (coldStep === 1) {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ etag: '"cold-empty-1"' }),
              json: async () => ({
                state: "absent",
                attributions_by_git_id: {},
                attributions_by_oid: {},
                profiles: {},
              }),
            };
          }
          if (coldStep === 2) {
            return {
              ok: false,
              status: 304,
              headers: new Headers({ etag: '"cold-empty-1"' }),
              json: async () => {
                throw new Error("304 must not read JSON body");
              },
            };
          }
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"hydrated-2"' }),
            json: async () => ({
              state: "current",
              attributions_by_git_id: { "git:aaaaaaaaaaaa": "OctoAlice" },
              attributions_by_oid: {},
              profiles: {
                OctoAlice: {
                  login: "OctoAlice",
                  name: "Alice Octocat",
                  avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
                },
              },
            }),
          };
        }
        return origFetch(url, init);
      };

      const coldState = internals.emptyState();
      coldState.headRevision = SHA_UNLINKED;
      internals.setStateForTests(coldState);
      internals.appendPage([unlinkedCommit, aliceCommit], null, {
        is_repo: true,
        page: 0,
        scope_fingerprint: "gh-cold-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: SHA_UNLINKED,
          scope_fingerprint: "gh-cold-fp",
        },
      });
      internals.renderPanel();
      responses.set(`/api/git/commit/${SHA_ALICE}`, aliceDetail);
      await internals.selectCommit(SHA_ALICE);
      const coldRowBefore = document
        .getElementById("tab-git")
        ?.querySelector(`.git-graph-row[data-revision="${SHA_ALICE}"]`);
      assertEqual(
        "contributor identity: cold empty GET leaves icon-only local Git author label before hydration",
        {
          ariaLabel:
            coldRowBefore
              ?.querySelector(".git-graph-meta > .actor-identity")
              ?.getAttribute("aria-label") ?? null,
          actorName: coldRowBefore?.querySelector(".actor-name") ?? null,
          avatarImg: coldRowBefore?.querySelector("img") ?? null,
        },
        { ariaLabel: "alice-laptop", actorName: null, avatarImg: null },
      );
      // Second call (304) still revalidates with cached ETag and does not latch empty.
      await internals.loadContributorIdentities();
      // Third call picks up hydrated identities and repaints BOTH list row and mounted byline.
      await internals.loadContributorIdentities();
      // Fourth call is latched now that hydrated identities loaded (no extra GET without force).
      await internals.loadContributorIdentities();
      assertEqual(
        "contributor identity: cold empty GET revalidates with If-None-Match until hydrated",
        coldHeadersSeen,
        [null, '"cold-empty-1"', '"cold-empty-1"'],
      );
      const coldRowAfter = document
        .getElementById("tab-git")
        ?.querySelector(`.git-graph-row[data-revision="${SHA_ALICE}"]`);
      assertEqual(
        "contributor identity: list row repaints icon-only avatar and label after cold-to-hydrated transition",
        {
          ariaLabel:
            coldRowAfter
              ?.querySelector(".git-graph-meta > .actor-identity")
              ?.getAttribute("aria-label") ?? null,
          actorName: coldRowAfter?.querySelector(".actor-name") ?? null,
          avatarSrc:
            coldRowAfter?.querySelector("img.actor-avatar-image")?.getAttribute("src") ?? null,
          hasAge: Boolean(coldRowAfter?.querySelector(".git-graph-age")?.textContent),
        },
        {
          ariaLabel: "Alice Octocat",
          actorName: null,
          avatarSrc: "https://avatars.githubusercontent.com/u/1?s=40",
          hasAge: true,
        },
      );
      const coldByline = document
        .getElementById("preview-pane")
        ?.querySelector(".git-commit-byline");
      assertEqual(
        "contributor identity: mounted detail byline repaints after cold-to-hydrated transition",
        coldByline?.querySelector(".git-commit-author")?.textContent ?? null,
        "Alice Octocat",
      );
      assertEqual(
        "contributor identity: mounted detail byline paints @login after cold-to-hydrated transition",
        coldByline?.querySelector(".git-commit-author-login")?.textContent ?? null,
        "@OctoAlice",
      );
      internals.teardown();

      // 6. Live `sdk().objects.projection({ name: "github-contributors" })` subscription repaints
      //    commits automatically on projection updates and cleans up on `teardown()`.
      const origObjects = sandbox.metabrowser.objects;
      const projListeners = new Set();
      let projValue = {
        state: "absent",
        attributions_by_git_id: {},
        attributions_by_oid: {},
        profiles: {},
      };
      let projAcquires = 0;
      let projReleases = 0;
      sandbox.metabrowser.objects = {
        projection(ref) {
          if (ref?.name !== "github-contributors") {
            throw new Error(`unexpected projection ${ref?.name}`);
          }
          projAcquires += 1;
          return {
            ref,
            get: () => projValue,
            freshness: () => "current",
            error: () => null,
            refresh: async () => projValue,
            subscribe(fn) {
              projListeners.add(fn);
              return () => {
                projListeners.delete(fn);
              };
            },
            release() {
              projReleases += 1;
            },
          };
        },
      };
      try {
        const projState = internals.emptyState();
        projState.headRevision = SHA_UNLINKED;
        internals.setStateForTests(projState);
        internals.appendPage([unlinkedCommit, aliceCommit], null, {
          is_repo: true,
          page: 0,
          scope_fingerprint: "gh-proj-fp",
          graph_checkpoint: {
            version: 1,
            prior_swimlanes: [],
            color_index: 0,
            head_revision: SHA_UNLINKED,
            scope_fingerprint: "gh-proj-fp",
          },
        });
        internals.renderPanel();
        const aliceRowBefore = document
          .getElementById("tab-git")
          ?.querySelector(`.git-graph-row[data-revision="${SHA_ALICE}"]`);
        await internals.loadContributorIdentities();
        assertEqual("contributor identity: projection acquired once", projAcquires, 1);
        assertEqual("contributor identity: projection subscriber attached", projListeners.size, 1);
        projValue = {
          state: "current",
          attributions_by_git_id: {
            "git:aaaaaaaaaaaa": "OctoAlice",
            "git:999999999999": "EvilHost",
          },
          attributions_by_oid: {},
          profiles: {
            OctoAlice: {
              login: "OctoAlice",
              name: "Alice Octocat",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
            EvilHost: {
              login: "EvilHost",
              name: "Evil Host",
              avatar_url: "https://evil.example/tracker.png",
            },
          },
        };
        for (const fn of [...projListeners]) {
          fn();
        }
        const aliceRowAfter = document
          .getElementById("tab-git")
          ?.querySelector(`.git-graph-row[data-revision="${SHA_ALICE}"]`);
        assertEqual(
          "contributor identity: projection update patches row in place without tearing it down",
          aliceRowAfter === aliceRowBefore,
          true,
        );
        const aliceImgAfter = aliceRowAfter?.querySelector("img.actor-avatar-image") ?? null;
        assertEqual(
          "contributor identity: projection update repaints Commits row as icon-only avatar automatically",
          {
            ariaLabel:
              aliceRowAfter
                ?.querySelector(".git-graph-meta > .actor-identity")
                ?.getAttribute("aria-label") ?? null,
            actorName: aliceRowAfter?.querySelector(".actor-name") ?? null,
            avatarSrc: aliceImgAfter?.getAttribute("src") ?? null,
            hasAge: Boolean(aliceRowAfter?.querySelector(".git-graph-age")?.textContent),
          },
          {
            ariaLabel: "Alice Octocat",
            actorName: null,
            avatarSrc: "https://avatars.githubusercontent.com/u/1?s=40",
            hasAge: true,
          },
        );
        // A later display-name change with the same avatar URL updates aria-label without
        // replacing the mounted avatar <img> node.
        projValue = {
          ...projValue,
          profiles: {
            ...projValue.profiles,
            OctoAlice: {
              login: "OctoAlice",
              name: "Alice M. Octocat",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
          },
        };
        for (const fn of [...projListeners]) {
          fn();
        }
        assertEqual(
          "contributor identity: name-only update preserves avatar img node and updates aria-label",
          {
            sameImg: aliceRowAfter?.querySelector("img.actor-avatar-image") === aliceImgAfter,
            ariaLabel:
              aliceRowAfter
                ?.querySelector(".git-graph-meta > .actor-identity")
                ?.getAttribute("aria-label") ?? null,
            actorName: aliceRowAfter?.querySelector(".actor-name") ?? null,
          },
          {
            sameImg: true,
            ariaLabel: "Alice M. Octocat",
            actorName: null,
          },
        );
        // Arbitrary external avatar hosts are rejected while GitHub avatars render in tooltips.
        assertEqual(
          "contributor identity: non-GitHub avatar host is rejected",
          internals.resolveCommitAuthor(unlinkedCommit).avatarUrl,
          null,
        );
        assertContains(
          "contributor identity: commit hover tooltip renders cached GitHub avatar",
          internals.renderCommitTooltip(aliceDetail),
          'src="https://avatars.githubusercontent.com/u/1?s=40"',
        );
        internals.teardown();
        assertEqual(
          "contributor identity: teardown unsubscribes projection",
          projListeners.size,
          0,
        );
        assertEqual("contributor identity: teardown releases projection handle", projReleases, 1);
      } finally {
        sandbox.metabrowser.objects = origObjects;
      }
    } finally {
      sandbox.fetch = origFetch;
      sandbox.METABROWSER_REPOSITORY_CONTEXT = origRepoCtx;
      internals.teardown();
    }
  }

  // ── Tight-space nav row compaction vs full-length summary & hover ──
  {
    const SHA_C1 = "1".repeat(40);
    const SHA_C2 = "2".repeat(40);
    const SHA_C3 = "3".repeat(40);
    const refCleanup = {
      id: "refs/remotes/origin/consolidation/phase1-storage-cleanup",
      name: "origin/consolidation/phase1-storage-cleanup",
      kind: "remote",
      revision: SHA_C1,
    };
    const refCache = {
      id: "refs/remotes/origin/consolidation/phase1-query-cache",
      name: "origin/consolidation/phase1-query-cache",
      kind: "remote",
      revision: SHA_C2,
    };
    const refMigrations = {
      id: "refs/remotes/origin/consolidation/phase2-migrations",
      name: "origin/consolidation/phase2-migrations",
      kind: "remote",
      revision: SHA_C3,
    };
    const refMain = {
      id: "refs/heads/main",
      name: "main",
      kind: "branch",
      revision: SHA_C1,
      is_head: true,
    };
    const commits = [
      {
        id: SHA_C1,
        parent_ids: [SHA_C2],
        subject: "Clean up phase1 storage",
        author: { name: "Ada" },
        committed_at: 1700000300,
        refs: [refMain, refCleanup],
      },
      {
        id: SHA_C2,
        parent_ids: [SHA_C3],
        subject: "Add phase1 query cache",
        author: { name: "Ada" },
        committed_at: 1700000200,
        refs: [refCache],
      },
      {
        id: SHA_C3,
        parent_ids: [],
        subject: "Prepare phase2 migrations",
        author: { name: "Ada" },
        committed_at: 1700000100,
        refs: [refMigrations],
      },
    ];
    const nextState = internals.emptyState();
    nextState.headRevision = SHA_C1;
    internals.setStateForTests(nextState);
    internals.appendPage(commits, null, {
      is_repo: true,
      page: 0,
      scope_fingerprint: "compact-ref-fp",
      graph_checkpoint: {
        version: 1,
        prior_swimlanes: [],
        color_index: 0,
        head_revision: SHA_C1,
        scope_fingerprint: "compact-ref-fp",
      },
    });
    const firstMap = internals.compactNavRefLabels();
    const secondMap = internals.compactNavRefLabels();
    assertTrue(
      "compact nav refs: memoized map reused when corpus is unchanged",
      firstMap !== null && firstMap === secondMap,
    );
    const panel = document.getElementById("tab-git") ?? document.createElement("div");
    if (!panel.id) {
      panel.id = "tab-git";
      document.register("tab-git", panel);
    }
    internals.renderPanel();
    const navHtml = panel.innerHTML;
    // Commits nav rows render compacted <=18-char labels while preserving full names in
    // data-tip-text and data-ref-menu.
    for (const ref of [refCleanup, refCache, refMigrations]) {
      const compacted = firstMap.get(ref.name);
      assertTrue(
        `compact nav row: ${ref.name} compacted to <=18 chars`,
        typeof compacted === "string" &&
          Array.from(compacted).length <= sandbox.metabrowser.DEFAULT_COMPACT_REF_MAX_CHARS &&
          compacted.includes("…"),
      );
      assertContains(
        `compact nav row: visible label is compacted for ${ref.name}`,
        navHtml,
        `<span class="git-ref-label" aria-hidden="true">${compacted}</span><span class="sr-only">${ref.name}</span>`,
      );
      assertContains(
        `compact nav row: data-tip-text keeps full name for ${ref.name}`,
        navHtml,
        `data-tip-text="${ref.name}"`,
      );
      assertContains(
        `compact nav row: data-ref-menu keeps full name for ${ref.name}`,
        navHtml,
        `&quot;label&quot;:&quot;${ref.name}&quot;`,
      );
    }
    assertContains(
      "compact nav row: short ref main stays untouched",
      navHtml,
      '<span class="git-ref-label">main</span>',
    );
    // Commit summary header and commit hover tooltip MUST keep full untruncated labels.
    const detail = {
      is_repo: true,
      commit: commits[0],
      body: "",
      stats: { files_changed: 1, insertions: 2, deletions: 1 },
    };
    const fullSummaryHtml = internals.renderCommitSummary(detail);
    assertContains(
      "commit summary page: keeps full untruncated ref label",
      fullSummaryHtml,
      `<span class="git-ref-label">${refCleanup.name}</span>`,
    );
    const hoverTooltipHtml = internals.renderCommitTooltip(detail);
    assertContains(
      "commit hover tooltip: keeps full untruncated ref label",
      hoverTooltipHtml,
      `<span class="git-ref-label">${refCleanup.name}</span>`,
    );
    internals.teardown();
  }

  // ── "Show merges" checkbox (default off), compact physics-spaced merges, and toggle (mb-aw7x) ──
  //
  // With "Show merges" unchecked (the default):
  // - Plain merges (no refs) compact to message-less graph connector rows whose heights tighten
  //   with consecutive merge run length (10 px for 1, down to 6 px for 4+).
  // - Ref-bearing merges stay 22 px so ref chips never clip, while omitting repetitive merge text.
  // - Keyboard J/K skips bare compact merge rows; direct click still selects them.
  // Checking "Show merges" restores full 22 px `.git-graph-row-merge` rows with non-bold subjects,
  // author icons, ages, and J/K stepping across every row — with zero network fetches.
  {
    const toolbar = document.register("nav-toolbar-git", document.createElement("div"));
    const metadata = document.register("nav-metadata-git", document.createElement("div"));
    const SHA_REF_MERGE = "1".repeat(40);
    const SHA_SINGLE_MERGE = "2".repeat(40);
    const SHA_FEAT = "3".repeat(40);
    const SHA_RUN_1 = "4".repeat(40);
    const SHA_RUN_2 = "5".repeat(40);
    const SHA_RUN_3 = "6".repeat(40);
    const SHA_RUN_4 = "7".repeat(40);
    const SHA_ROOT = "8".repeat(40);
    const commits = [
      {
        id: SHA_REF_MERGE,
        short_id: SHA_REF_MERGE.slice(0, 7),
        parent_ids: [SHA_SINGLE_MERGE, SHA_ROOT],
        subject: "Merge pull request #100 from release/v1",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_800,
        committed_at: 1_700_000_800,
        refs: [{ kind: "local_branch", name: "main", is_head: true }],
      },
      {
        id: SHA_SINGLE_MERGE,
        short_id: SHA_SINGLE_MERGE.slice(0, 7),
        parent_ids: [SHA_FEAT, SHA_ROOT],
        subject: "Merge pull request #42 from feature/demo",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_700,
        committed_at: 1_700_000_700,
        refs: [],
      },
      {
        id: SHA_FEAT,
        short_id: SHA_FEAT.slice(0, 7),
        parent_ids: [SHA_RUN_1],
        subject: "feat: add demo",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_600,
        committed_at: 1_700_000_600,
        refs: [],
      },
      {
        id: SHA_RUN_1,
        short_id: SHA_RUN_1.slice(0, 7),
        parent_ids: [SHA_RUN_2, SHA_ROOT],
        subject: "Merge branch 'a'",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_500,
        committed_at: 1_700_000_500,
        refs: [],
      },
      {
        id: SHA_RUN_2,
        short_id: SHA_RUN_2.slice(0, 7),
        parent_ids: [SHA_RUN_3, SHA_ROOT],
        subject: "Merge branch 'b'",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_400,
        committed_at: 1_700_000_400,
        refs: [],
      },
      {
        id: SHA_RUN_3,
        short_id: SHA_RUN_3.slice(0, 7),
        parent_ids: [SHA_RUN_4, SHA_ROOT],
        subject: "Merge branch 'c'",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_300,
        committed_at: 1_700_000_300,
        refs: [],
      },
      {
        id: SHA_RUN_4,
        short_id: SHA_RUN_4.slice(0, 7),
        parent_ids: [SHA_ROOT, SHA_ROOT],
        subject: "Merge branch 'd'",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_200,
        committed_at: 1_700_000_200,
        refs: [],
      },
      {
        id: SHA_ROOT,
        short_id: SHA_ROOT.slice(0, 7),
        parent_ids: [],
        subject: "Initial commit",
        author: { name: "Ada Lovelace", email: "ada@example.invalid" },
        authored_at: 1_700_000_100,
        committed_at: 1_700_000_100,
        refs: [],
      },
    ];
    const savedMaxRows = sandbox.METABROWSER_SETTINGS.GIT_HISTORY_WINDOW_MAX_ROWS;
    const tabGit = document.getElementById("tab-git");
    const savedHeight = tabGit.clientHeight;
    tabGit.clientHeight = 400;
    const nextState = internals.emptyState();
    nextState.headRevision = SHA_REF_MERGE;
    internals.setStateForTests(nextState);
    internals.appendPage(commits, null, {
      is_repo: true,
      page: 0,
      commits,
      cursor: null,
      has_more: false,
      page_cursor: "merge-compact:0",
      previous_cursor: null,
      scope: "all",
      scope_refs: [],
      scope_fingerprint: "merge-compact-fp",
      graph_checkpoint: {
        version: 1,
        prior_swimlanes: [],
        color_index: 0,
        head_revision: SHA_REF_MERGE,
        scope_fingerprint: "merge-compact-fp",
      },
    });
    internals.renderPanel();

    const checkbox = toolbar.querySelector('input[data-chip-check="show-merges"]');
    assertEqual(
      "show-merges: defaults to false",
      {
        state: internals.getShowMerges(),
        checked: checkbox?.checked,
      },
      { state: false, checked: false },
    );

    // Verify per-row physics-compressed heights across the full 8-row page.
    assertEqual(
      "show-merges off: ref merge 22, single merge 8, feat 22, 4-merge run 7 each, root 22",
      commits.map((_, ord) => internals.rowHeightForOrdinal(ord)),
      [22, 8, 22, 7, 7, 7, 7, 22],
    );

    // Mount top 3 rows (WINDOW_MAX_ROWS = 3 in this harness): ref merge, single merge, feat.
    const refMergeRow = tabGit.querySelector(`.git-graph-row[data-revision="${SHA_REF_MERGE}"]`);
    const singleMergeRow = tabGit.querySelector(
      `.git-graph-row[data-revision="${SHA_SINGLE_MERGE}"]`,
    );
    const featRow = tabGit.querySelector(`.git-graph-row[data-revision="${SHA_FEAT}"]`);
    assertEqual(
      "show-merges off: row classes and content structure",
      {
        refMergeRefsOnly: Boolean(refMergeRow?.classList.contains("git-graph-row-merge-refs-only")),
        refMergeHasRefs: Boolean(refMergeRow?.querySelector(".git-graph-refs")),
        refMergeHasSubject: Boolean(refMergeRow?.querySelector(".git-graph-subject")),
        singleMergeCompact: Boolean(singleMergeRow?.classList.contains("git-graph-row-compact")),
        singleMergeHasSubject: Boolean(singleMergeRow?.querySelector(".git-graph-subject")),
        singleMergeItemHeight:
          singleMergeRow?.parentNode?.style.getPropertyValue("--git-row-height"),
        singleMergeHeight: singleMergeRow?.style.getPropertyValue("--git-row-height"),
        singleMergeSvgHeight: singleMergeRow?.querySelector(".git-graph-svg")?.style.height,
        singleMergeAria: singleMergeRow?.getAttribute("aria-label"),
        featIsMerge: Boolean(featRow?.classList.contains("git-graph-row-merge")),
        featHasSubject: Boolean(featRow?.querySelector(".git-graph-subject")),
      },
      {
        refMergeRefsOnly: true,
        refMergeHasRefs: true,
        refMergeHasSubject: false,
        singleMergeCompact: true,
        singleMergeHasSubject: false,
        singleMergeItemHeight: "8px",
        singleMergeHeight: "8px",
        singleMergeSvgHeight: "8px",
        singleMergeAria: "Merge pull request #42 from feature/demo",
        featIsMerge: false,
        featHasSubject: true,
      },
    );

    // Keyboard J (ArrowDown) from ordinal 0 (ref merge) skips compact merge (ordinal 1) -> ordinal 2 (feat).
    refMergeRow.focus();
    refMergeRow.dispatch("keydown", {
      key: "j",
      preventDefault() {},
      stopPropagation() {},
    });
    assertEqual(
      "show-merges off: J skips compact merge row to authored commit",
      document.activeElement?.dataset.revision,
      SHA_FEAT,
    );
    // And K (ArrowUp) from ordinal 2 skips compact merge back to ordinal 0 (ref merge).
    featRow.dispatch("keydown", {
      key: "k",
      preventDefault() {},
      stopPropagation() {},
    });
    assertEqual(
      "show-merges off: K skips compact merge row back to ref-bearing merge",
      document.activeElement?.dataset.revision,
      SHA_REF_MERGE,
    );

    // Checking the "Show merges" checkbox expands every merge row to 22 px with zero fetches.
    const fetchesBefore = fetchCount;
    checkbox.checked = true;
    checkbox.dispatch("change", { target: checkbox });
    assertEqual("show-merges on: zero network fetches on toggle", fetchCount, fetchesBefore);
    assertEqual("show-merges on: state updates to true", internals.getShowMerges(), true);
    assertEqual(
      "show-merges on: all rows expand to 22 px",
      commits.map((_, ord) => internals.rowHeightForOrdinal(ord)),
      commits.map(() => 22),
    );
    const expandedMergeRow = tabGit.querySelector(
      `.git-graph-row[data-revision="${SHA_SINGLE_MERGE}"]`,
    );
    const expandedRefRow = tabGit.querySelector(`.git-graph-row[data-revision="${SHA_REF_MERGE}"]`);
    assertEqual(
      "show-merges on: merge rows restore full non-bold subjects and meta",
      {
        singleHasMergeClass: Boolean(expandedMergeRow?.classList.contains("git-graph-row-merge")),
        singleIsCompact: Boolean(expandedMergeRow?.classList.contains("git-graph-row-compact")),
        singleSubject: expandedMergeRow?.querySelector(".git-graph-subject")?.innerHTML,
        refHasSubject: Boolean(expandedRefRow?.querySelector(".git-graph-subject")),
      },
      {
        singleHasMergeClass: true,
        singleIsCompact: false,
        singleSubject: "Merge pull request #42 from feature/demo",
        refHasSubject: true,
      },
    );
    // With Show merges ON, J from ordinal 0 lands on ordinal 1 (the merge commit itself).
    expandedRefRow.focus();
    expandedRefRow.dispatch("keydown", {
      key: "j",
      preventDefault() {},
      stopPropagation() {},
    });
    assertEqual(
      "show-merges on: J visits merge commit row",
      document.activeElement?.dataset.revision,
      SHA_SINGLE_MERGE,
    );

    // Teardown resets showMerges back to default false and unchecks the toolbar checkbox.
    internals.teardown();
    assertEqual(
      "show-merges: teardown resets to default false",
      {
        state: internals.getShowMerges(),
        checked: checkbox?.checked,
      },
      { state: false, checked: false },
    );

    // Review A2 regression: toggling Show merges ON writes scrollTop AFTER growing spacers
    // so a clamping scroller never jumps backward.
    {
      const savedFetch = sandbox.fetch;
      const clampState = internals.emptyState();
      clampState.headRevision = SHA_REF_MERGE;
      internals.setStateForTests(clampState);
      internals.appendPage(commits, null, {
        is_repo: true,
        page: 0,
        commits,
        cursor: null,
        has_more: false,
        page_cursor: "a2:0",
        previous_cursor: null,
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "a2-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: SHA_REF_MERGE,
          scope_fingerprint: "a2-fp",
        },
      });
      tabGit.clientHeight = 40;
      internals.renderPanel();
      // Scroll to ordinal 5 (in the 6 px merge run: compact offset = 22+10+22+6+6 = 66 px;
      // compact total = 100 px, max compact scroll = 60 px; expanded offset for ordinal 5 is
      // 5 * 22 = 110 px, which would be clamped to 60 px if written before spacers expand).
      tabGit.scrollTop = 60;
      internals.renderVirtualRows(true);
      const beforeOrdinal = clampState.virtualWindow.ordinalAtScrollTop(tabGit.scrollTop).ordinal;
      // Simulate real-browser scrollTop clamping against live spacer heights!
      const listEl = tabGit.querySelector(".git-graph-list");
      let rawScrollTop = tabGit.scrollTop;
      const originalDescriptor = Object.getOwnPropertyDescriptor(tabGit, "scrollTop");
      Object.defineProperty(tabGit, "scrollTop", {
        configurable: true,
        get() {
          return rawScrollTop;
        },
        set(val) {
          const topPx = parseFloat(
            listEl.querySelector(".git-history-spacer-top")?.style.height || "0",
          );
          const botPx = parseFloat(
            listEl.querySelector(".git-history-spacer-bottom")?.style.height || "0",
          );
          const minH = parseFloat(listEl.style.minHeight || "0");
          const mountedH = Array.from(
            listEl.querySelector(".git-history-window")?.children || [],
          ).reduce(
            (sum, item) =>
              sum + (parseFloat(item.style.getPropertyValue("--git-row-height")) || 22),
            0,
          );
          const totalH = Math.max(minH, topPx + mountedH + botPx);
          const maxScroll = Math.max(0, totalH - tabGit.clientHeight);
          rawScrollTop = Math.max(0, Math.min(val, maxScroll));
        },
      });
      try {
        internals.setShowMerges(true);
        const afterOrdinal = clampState.virtualWindow.ordinalAtScrollTop(tabGit.scrollTop).ordinal;
        assertEqual(
          "A2: toggling Show merges ON preserves anchored ordinal without browser scroll clamping",
          afterOrdinal,
          beforeOrdinal,
        );
      } finally {
        if (originalDescriptor) {
          Object.defineProperty(tabGit, "scrollTop", originalDescriptor);
        } else {
          delete tabGit.scrollTop;
          tabGit.scrollTop = 0;
        }
        sandbox.fetch = savedFetch;
        internals.teardown();
      }
    }

    // Review A3 regression: pressing J across a page boundary skips leading compact merges on
    // the next page, focuses the landed authored commit, and selects it without racing.
    {
      const savedLog = responses.get("/api/git/log");
      const page0 = [commits[2], commits[3]]; // [feat (0), compact merge (1)]
      const page1 = [commits[4], commits[7]]; // [compact merge (2), root (3)]
      responses.set("/api/git/log", () => ({
        is_repo: true,
        page: 1,
        commits: page1,
        cursor: null,
        has_more: false,
        page_cursor: "a3:1",
        previous_cursor: "a3:0",
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "a3-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: page0[0].id,
          scope_fingerprint: "a3-fp",
        },
      }));
      try {
        tabGit.clientHeight = 30;
        const pageState = internals.emptyState();
        pageState.headRevision = page0[0].id;
        internals.setStateForTests(pageState);
        internals.appendPage(page0, "cursor-page-1", {
          is_repo: true,
          page: 0,
          commits: page0,
          cursor: "cursor-page-1",
          has_more: true,
          page_cursor: "a3:0",
          previous_cursor: null,
          scope: "all",
          scope_refs: [],
          scope_fingerprint: "a3-fp",
          graph_checkpoint: {
            version: 1,
            prior_swimlanes: [],
            color_index: 0,
            head_revision: page0[0].id,
            scope_fingerprint: "a3-fp",
          },
        });
        internals.renderPanel();
        const startRow = tabGit.querySelector(`.git-graph-row[data-revision="${SHA_FEAT}"]`);
        startRow.focus();
        startRow.dispatch("keydown", {
          key: "j",
          preventDefault() {},
          stopPropagation() {},
        });
        await new Promise((resolve) => setTimeout(resolve, 20));
        assertEqual(
          "A3: J across page boundary skips compact merges, focuses landed commit, and selects it",
          {
            activeRevision: document.activeElement?.dataset.revision,
            selectedId: pageState.selectedId,
            pendingSelectionOrdinal: pageState.pendingSelectionOrdinal,
          },
          {
            activeRevision: SHA_ROOT,
            selectedId: SHA_ROOT,
            pendingSelectionOrdinal: null,
          },
        );
      } finally {
        if (savedLog === undefined) {
          responses.delete("/api/git/log");
        } else {
          responses.set("/api/git/log", savedLog);
        }
        internals.teardown();
      }
    }

    // Swappable graph-side setting: defaults to "left" (traditional left-hand graph) and
    // flips cleanly to "right" via setGraphSide without rebuilding rows.
    {
      const sideState = internals.emptyState();
      sideState.headRevision = SHA_REF_MERGE;
      internals.setStateForTests(sideState);
      internals.appendPage(commits.slice(0, 3), null, {
        is_repo: true,
        page: 0,
        commits: commits.slice(0, 3),
        cursor: null,
        has_more: false,
        page_cursor: "side:0",
        previous_cursor: null,
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "side-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: SHA_REF_MERGE,
          scope_fingerprint: "side-fp",
        },
      });
      internals.renderPanel();
      const sideList = tabGit.querySelector(".git-graph-list");
      assertEqual(
        "graph-side: defaults to left",
        {
          state: internals.getGraphSide(),
          attr: sideList?.dataset.graphSide,
        },
        { state: "left", attr: "left" },
      );
      internals.setGraphSide("right");
      assertEqual(
        "graph-side: setGraphSide('right') swaps attribute immediately",
        {
          state: internals.getGraphSide(),
          attr: sideList?.dataset.graphSide,
        },
        { state: "right", attr: "right" },
      );
      internals.teardown();
      assertEqual("graph-side: teardown restores default left", internals.getGraphSide(), "left");
    }

    // Review B1 + B3 regressions:
    // - B1: boundary row rebuilds its neighbor-dependent spline when the next page appends
    //   a continuing diagonal shift (avoiding a stale vertical-exit C1 kink).
    // - B3: calling setShowMerges while Commits is hidden invalidates mountedRange without
    //   rendering against another tab's shared scroller offset.
    {
      const savedDisplay = tabGit.style.display;
      const bState = internals.emptyState();
      bState.headRevision = SHA_REF_MERGE;
      internals.setStateForTests(bState);
      // 3-row diagonal split across page 0 ([m1, m2, m3, b1, b2, c1, c2]) and page 1 ([c3, ...]).
      const mk = (hex, parents) =>
        commit(
          hex.repeat(40),
          parents.map((p) => p.repeat(40)),
          `c-${hex}`,
        );
      const allDiag = [
        mk("1", ["2", "a"]),
        mk("2", ["3", "b"]),
        mk("3", ["4", "c"]),
        mk("4", ["5", "d"]),
        mk("a", ["5"]),
        mk("b", ["6"]),
        mk("c", ["7"]),
        mk("5", ["6"]),
        mk("6", ["7"]),
        mk("7", ["8"]),
        mk("8", ["9"]),
        mk("d", ["9"]),
        mk("9", []),
      ];
      // Put c1 ("5") and c2 ("6") at the end of page 0, and c3 ("7") at the start of page 1.
      const p0Commits = allDiag.slice(0, 9);
      const p1Commits = allDiag.slice(9);
      const pre = sandbox.MetabrowserGitGraph.computeSwimlanes(p0Commits, {
        headRevision: p0Commits[0].id,
      });
      bState.headRevision = p0Commits[0].id;
      internals.appendPage(p0Commits, "diag:1", {
        is_repo: true,
        page: 0,
        commits: p0Commits,
        cursor: "diag:1",
        has_more: true,
        page_cursor: "diag:0",
        previous_cursor: null,
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "diag-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: p0Commits[0].id,
          scope_fingerprint: "diag-fp",
        },
      });
      tabGit.clientHeight = 66;
      // Scroll so ordinal 8 (last row of page 0, "6") is mounted before page 1 arrives.
      tabGit.scrollTop = bState.virtualWindow.rebaseToOrdinal(8, 66, "end");
      internals.renderPanel();
      const beforeRow = tabGit.querySelector(`.git-graph-row[data-ordinal="8"]`);
      const beforePaths = beforeRow
        ?.querySelector(".git-graph-svg")
        ?.children.filter((c) => c.tagName === "path")
        .map((c) => c.getAttribute("d") ?? "");
      assertTrue(
        "B1 setup: boundary row exits vertically (cubic C) before page 1 arrives",
        Boolean(beforePaths?.some((d) => d.includes(" C "))) &&
          !beforePaths?.some((d) => d.includes(" L ")),
      );
      // Append page 1 with checkpoint from page 0: boundary row 8 must rebuild to straight `L`!
      internals.appendPage(p1Commits, null, {
        is_repo: true,
        page: 1,
        commits: p1Commits,
        cursor: null,
        has_more: false,
        page_cursor: "diag:1",
        previous_cursor: "diag:0",
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "diag-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: pre.trailingSwimlanes,
          color_index: pre.colorIndex,
          head_revision: p0Commits[0].id,
          scope_fingerprint: "diag-fp",
        },
      });
      // Page 1 starts at pageNumber * LOG_LIMIT in appendPage; adjust startOrdinal for synthetic p0 size.
      const p1Entry = bState.pageCache.peek(1);
      if (p1Entry) {
        p1Entry.startOrdinal = p0Commits.length;
        bState.rowCount = allDiag.length;
        bState.virtualWindow.setRowCount(allDiag.length);
      }
      internals.renderVirtualRows(true);
      const afterRow = tabGit.querySelector(`.git-graph-row[data-ordinal="8"]`);
      const afterPaths = afterRow
        ?.querySelector(".git-graph-svg")
        ?.children.filter((c) => c.tagName === "path")
        .map((c) => c.getAttribute("d") ?? "");
      assertTrue(
        "B1: boundary row rebuilds to straight diagonal (L) once page 1 appends",
        Boolean(afterPaths?.some((d) => /^M \d+ 0 L \d+ 22$/.test(d))),
      );

      // B3: hidden panel calling setShowMerges invalidates mountedRange without rendering.
      internals.setShowMerges(true);
      tabGit.style.display = "none";
      tabGit.scrollTop = 9999;
      internals.setShowMerges(false);
      assertEqual(
        "B3: setShowMerges while Commits is hidden skips rendering against shared scroller",
        bState.mountedRange,
        null,
      );
      tabGit.style.display = savedDisplay;
      tabGit.scrollTop = 0;
      internals.teardown();
    }

    document.byId.delete("nav-toolbar-git");
    document.byId.delete("nav-metadata-git");
    toolbar.remove();
    metadata.remove();
    tabGit.clientHeight = savedHeight;
    sandbox.METABROWSER_SETTINGS.GIT_HISTORY_WINDOW_MAX_ROWS = savedMaxRows;
  }

  // ── B5: Page swimlanes cached across scroll ticks & .git-graph-more preserved ──
  {
    const pageCommits = Array.from({ length: 40 }, (_, i) => {
      const id = i.toString(16).padStart(40, "a");
      const parent = i + 1 < 40 ? [(i + 1).toString(16).padStart(40, "a")] : [];
      return commit(id, parent, `commit ${i}`);
    });
    const nextState = internals.emptyState();
    nextState.headRevision = pageCommits[0].id;
    internals.setStateForTests(nextState);
    internals.appendPage(pageCommits, "page:1", {
      is_repo: true,
      page: 0,
      commits: pageCommits,
      cursor: "page:1",
      has_more: true,
      page_cursor: "b5:0",
      previous_cursor: null,
      scope: "all",
      scope_refs: [],
      scope_fingerprint: "b5-fp",
      graph_checkpoint: {
        version: 1,
        prior_swimlanes: [],
        color_index: 0,
        head_revision: pageCommits[0].id,
        scope_fingerprint: "b5-fp",
      },
    });
    let swimlaneCalls = 0;
    const realGraph = sandbox.MetabrowserGitGraph;
    sandbox.MetabrowserGitGraph = Object.freeze({
      ...realGraph,
      computeSwimlanes: (...args) => {
        swimlaneCalls += 1;
        return realGraph.computeSwimlanes(...args);
      },
    });
    try {
      const tabGit = document.getElementById("tab-git");
      const origClientHeight = tabGit.clientHeight;
      tabGit.clientHeight = 200;
      nextState.loading = true;
      nextState.loadingPage = nextState.nextPageNumber;
      internals.renderPanel();
      const list = tabGit.querySelector(".git-graph-list");
      const moreBefore = list?.querySelector(".git-graph-more");
      for (let scroll = 80; scroll <= 400; scroll += 80) {
        tabGit.scrollTop = scroll;
        internals.renderVirtualRows();
      }
      const moreAfter = list?.querySelector(".git-graph-more");
      assertEqual(
        "B5: scrolling through a cached page computes swimlanes once and keeps .git-graph-more node",
        { swimlaneCalls, sameMoreNode: Boolean(moreBefore && moreBefore === moreAfter) },
        { swimlaneCalls: 1, sameMoreNode: true },
      );
      tabGit.clientHeight = origClientHeight;
    } finally {
      sandbox.MetabrowserGitGraph = realGraph;
      internals.teardown();
    }
  }

  // ── A7: appendPage bumps refColorsVersion when later page changes compacted ref labels ──
  {
    const refA = "feature/alpha/shared";
    const refB = "feature/beta/shared";
    const prevCompact = sandbox.metabrowser.compactRefLabels;
    // Simulate disambiguating compaction: alone -> "shared", with colliding tail -> "<parent>/shared".
    sandbox.metabrowser.compactRefLabels = (labels) => {
      const list = Array.from(labels);
      const out = new Map();
      const tailCounts = new Map();
      for (const name of list) {
        const tail = name.split("/").at(-1);
        tailCounts.set(tail, (tailCounts.get(tail) ?? 0) + 1);
      }
      for (const name of list) {
        const parts = name.split("/");
        const tail = parts.at(-1);
        out.set(name, (tailCounts.get(tail) ?? 0) > 1 ? parts.slice(-2).join("/") : tail);
      }
      return out;
    };
    try {
      const c1 = commit(SHA_A, [SHA_B], "first", [
        { id: `refs/heads/${refA}`, name: refA, kind: "branch", is_head: true },
      ]);
      const c2 = commit(SHA_B, [], "second", [
        { id: `refs/heads/${refB}`, name: refB, kind: "branch", is_head: false },
      ]);
      const nextState = internals.emptyState();
      nextState.headRevision = SHA_A;
      internals.setStateForTests(nextState);
      internals.appendPage([c1], "p1", {
        is_repo: true,
        page: 0,
        commits: [c1],
        cursor: "p1",
        has_more: true,
        page_cursor: "a7:0",
        previous_cursor: null,
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "a7-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [],
          color_index: 0,
          head_revision: SHA_A,
          scope_fingerprint: "a7-fp",
        },
      });
      internals.renderPanel();
      const tabGit = document.getElementById("tab-git");
      const refsHtmlBefore =
        tabGit?.querySelector(`.git-graph-row[data-revision="${SHA_A}"] .git-graph-refs`)
          ?.innerHTML ?? "";
      internals.appendPage([c2], null, {
        is_repo: true,
        page: 1,
        commits: [c2],
        cursor: null,
        has_more: false,
        page_cursor: "a7:1",
        previous_cursor: "a7:0",
        scope: "all",
        scope_refs: [],
        scope_fingerprint: "a7-fp",
        graph_checkpoint: {
          version: 1,
          prior_swimlanes: [{ id: SHA_B, color: "var(--git-ref-head)" }],
          color_index: 0,
          head_revision: SHA_A,
          scope_fingerprint: "a7-fp",
        },
      });
      internals.renderPanel();
      const refsHtmlAfter =
        tabGit?.querySelector(`.git-graph-row[data-revision="${SHA_A}"] .git-graph-refs`)
          ?.innerHTML ?? "";
      assertEqual(
        "A7: recycled row refreshes compacted ref badge when later page introduces disambiguating ref",
        {
          changed: refsHtmlBefore !== refsHtmlAfter,
          beforeHasShort: refsHtmlBefore.includes(">shared<"),
          afterHasDisambiguated: refsHtmlAfter.includes(">alpha/shared<"),
        },
        { changed: true, beforeHasShort: true, afterHasDisambiguated: true },
      );
    } finally {
      if (prevCompact === undefined) {
        delete sandbox.metabrowser.compactRefLabels;
      } else {
        sandbox.metabrowser.compactRefLabels = prevCompact;
      }
      internals.teardown();
    }
  }

  // ── D3: steady-state scroll skips full-subtree querySelector(".git-graph-more") ──
  {
    const commits = Array.from({ length: 80 }, (_, idx) => {
      const id = idx.toString(16).padStart(40, "c");
      const next = idx + 1 < 80 ? [(idx + 1).toString(16).padStart(40, "c")] : [];
      return commit(id, next, `commit ${idx}`);
    });
    const nextState = internals.emptyState();
    nextState.headRevision = commits[0].id;
    internals.setStateForTests(nextState);
    appendTestPage(commits, null);
    internals.renderPanel();
    const list = document.getElementById("tab-git")?.querySelector(".git-graph-list");
    let queryCalls = 0;
    const origQuerySelector = list.querySelector.bind(list);
    list.querySelector = (selector) => {
      if (selector === ".git-graph-more") {
        queryCalls += 1;
      }
      return origQuerySelector(selector);
    };
    try {
      const scroller = document.getElementById("tab-git");
      scroller.scrollTop = 480;
      internals.renderVirtualRows();
      scroller.scrollTop = 960;
      internals.renderVirtualRows();
      assertEqual(
        "D3: steady-state scroll does not call list.querySelector('.git-graph-more')",
        queryCalls,
        0,
      );
    } finally {
      list.querySelector = origQuerySelector;
      internals.teardown();
    }
  }

  if (failures.length > 0) {
    console.error(`FAILURES (${failures.length}):`);
    for (const failure of failures) {
      console.error(`  - ${failure}`);
    }
    process.exit(1);
  }
  console.log("OK git panel behavior");
  console.log(`commit loading session ${JSON.stringify(commitLoadingSession)}`);
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
