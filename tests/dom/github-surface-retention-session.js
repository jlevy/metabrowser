// Browserless invariant session for GitHub surface retention:
//   1. `github-list-chrome.js` (`mountListToolbar` suspend/resume)
//   2. `pulls-page.js` (`mountPullsPage` suspend/resume + URL query-param reconciliation)
//   3. `issues-page.js` (`mountIssuesPage` suspend/resume + URL query reconciliation + refresh part)
//   4. `issue-page.js` (`createIssueController` + `mountIssuePage` suspend/resume + savedData reset)
//
// `node tests/dom/github-surface-retention-session.js` prints structured JSON;
// `tests/test_github_surface_retention_js.py` holds it to its invariants.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const { withOperationalRequests } = require("./operational-requests-fixture.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

const VALID_AVATAR = "https://avatars.githubusercontent.com/u/1?s=40";
const RECORD_REV = "a".repeat(64);
const NOW_ISO = "2026-12-24T12:00:00Z";
const NOW_MS = Date.parse(NOW_ISO);

const turn = () => new Promise((resolve) => setImmediate(resolve));
async function settle(turns = 16) {
  for (let i = 0; i < turns; i += 1) {
    await turn();
  }
}

function createEventTracker() {
  /** @type {Map<string, Set<Function>>} */
  const map = new Map();
  return {
    addEventListener(type, listener, options) {
      let set = map.get(type);
      if (!set) {
        set = new Set();
        map.set(type, set);
      }
      set.add(listener);
      const sig = options && typeof options === "object" ? options.signal : null;
      if (sig && typeof sig.addEventListener === "function") {
        if (sig.aborted) {
          set.delete(listener);
          return;
        }
        sig.addEventListener(
          "abort",
          () => {
            set.delete(listener);
          },
          { once: true },
        );
      }
    },
    removeEventListener(type, listener) {
      map.get(type)?.delete(listener);
    },
    dispatch(type, event = {}) {
      for (const listener of [...(map.get(type) ?? [])]) {
        listener({ type, ...event });
      }
    },
    count(type) {
      return map.get(type)?.size ?? 0;
    },
  };
}

function createDom() {
  const docEvents = createEventTracker();
  function wrapElement(tag) {
    const el = new FakeElement(tag);
    el.ownerDocument = doc;
    el.tagName = String(tag).toUpperCase();
    el.scrollTop = 0;
    el.clientHeight = 600;
    const events = createEventTracker();
    el.addEventListener = (type, listener, options) => {
      events.addEventListener(type, listener, options);
      el.listeners.set(type, listener);
    };
    el.removeEventListener = (type, listener) => {
      events.removeEventListener(type, listener);
      if (el.listeners.get(type) === listener) {
        el.listeners.delete(type);
      }
    };
    el.listenerCount = (type) => events.count(type);
    el.dispatch = (type, event = {}) => {
      const ev = {
        type,
        target: el,
        defaultPrevented: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
        stopPropagation() {},
        ...event,
      };
      events.dispatch(type, ev);
      return ev;
    };
    el.focus = () => {
      doc.activeElement = el;
      el.dispatch("focus");
    };
    el.blur = () => {
      if (doc.activeElement === el) {
        doc.activeElement = null;
      }
    };
    el.appendChild = (child) => {
      el.adopt(child);
      return child;
    };
    el.removeChild = (child) => {
      el.drop(child);
      return child;
    };
    el.insertBefore = (child, before) => {
      if (child && typeof child !== "string" && child.parentNode) {
        child.parentNode.drop?.(child);
      }
      const idx = before ? el.childNodes.indexOf(before) : -1;
      if (idx >= 0) {
        el.childNodes.splice(idx, 0, child);
        if (child && typeof child !== "string") {
          child.parentNode = el;
        }
      } else {
        el.adopt(child);
      }
      return child;
    };
    el.prepend = (...nodes) => {
      const first = el.childNodes[0] ?? null;
      for (const node of nodes) {
        el.insertBefore(node, first);
      }
    };
    el.after = (...nodes) => {
      const parent = el.parentNode;
      if (!parent) {
        return;
      }
      const idx = parent.childNodes.indexOf(el);
      const next = idx >= 0 ? (parent.childNodes[idx + 1] ?? null) : null;
      for (const node of nodes) {
        parent.insertBefore(node, next);
      }
    };
    el.before = (...nodes) => {
      const parent = el.parentNode;
      if (!parent) {
        return;
      }
      for (const node of nodes) {
        parent.insertBefore(node, el);
      }
    };
    el.replaceWith = (...nodes) => {
      const parent = el.parentNode;
      if (!parent) {
        return;
      }
      for (const node of nodes) {
        parent.insertBefore(node, el);
      }
      el.remove();
    };
    el.closest = (selector) => {
      for (let at = el; at; at = at.parentNode) {
        if (selector.startsWith("#")) {
          if (at.id === selector.slice(1)) {
            return at;
          }
        } else if (selector.startsWith(".")) {
          if (at.classList?.contains(selector.slice(1))) {
            return at;
          }
        }
      }
      return null;
    };
    const origSetAttr = el.setAttribute.bind(el);
    const origGetAttr = el.getAttribute.bind(el);
    const origRemoveAttr = el.removeAttribute.bind(el);
    el.setAttribute = (name, value) => {
      origSetAttr(name, value);
      if (name.startsWith("data-")) {
        el.attributes.set(name, String(value));
      }
    };
    el.getAttribute = (name) => {
      if (name.startsWith("data-")) {
        const camel = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
        if (Object.hasOwn(el.dataset, camel)) {
          return String(el.dataset[camel]);
        }
      }
      return origGetAttr(name);
    };
    el.removeAttribute = (name) => {
      origRemoveAttr(name);
      if (name.startsWith("data-")) {
        const camel = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
        delete el.dataset[camel];
      }
    };
    el.contains = (target) => {
      for (let cur = target; cur; cur = cur.parentNode) {
        if (cur === el) {
          return true;
        }
      }
      return false;
    };
    el.cloneNode = () => wrapElement(tag);
    Object.defineProperty(el, "parentElement", {
      configurable: true,
      get() {
        return el.parentNode instanceof FakeElement ? el.parentNode : null;
      },
    });
    Object.defineProperty(el, "children", {
      configurable: true,
      get() {
        return el.childNodes.filter((child) => child && typeof child !== "string");
      },
    });
    Object.defineProperty(el, "firstElementChild", {
      configurable: true,
      get() {
        return el.children[0] ?? null;
      },
    });
    el.querySelector = (sel) => el.querySelectorAll(sel)[0] ?? null;
    el.querySelectorAll = (sel) => {
      if (sel.startsWith(":scope > .")) {
        const cls = sel.slice(":scope > .".length);
        return el.children.filter((child) => child.classList?.contains(cls));
      }
      const out = [];
      const walk = (node) => {
        for (const child of node.childNodes ?? []) {
          if (!child || typeof child === "string") {
            continue;
          }
          const childId = child.id || child.getAttribute?.("id") || "";
          if (sel.startsWith(".") && child.classList?.contains(sel.slice(1))) {
            out.push(child);
          } else if (sel.startsWith("#") && childId === sel.slice(1)) {
            out.push(child);
          } else if (
            sel === 'pre[lang="mermaid"]' &&
            child.tagName === "PRE" &&
            child.getAttribute?.("lang") === "mermaid"
          ) {
            out.push(child);
          } else if (sel.startsWith("[id=") && childId && sel.includes(childId)) {
            out.push(child);
          }
          walk(child);
        }
      };
      walk(el);
      return out;
    };
    el.getBoundingClientRect = () => ({ top: 0, bottom: 52, height: 52, width: 600 });
    el.scrollIntoView = () => {
      doc.lastScrolledIntoView = el;
    };
    return el;
  }
  const doc = {
    activeElement: null,
    defaultView: null,
    visibilityState: "visible",
    lastScrolledIntoView: null,
    addEventListener: docEvents.addEventListener,
    removeEventListener: docEvents.removeEventListener,
    dispatch: docEvents.dispatch,
    listenerCount: docEvents.count,
    getElementById(id) {
      return doc.body.querySelector(`#${id}`);
    },
    importNode(node) {
      return node.cloneNode ? node.cloneNode(true) : wrapElement("svg");
    },
    createElement(tag) {
      return wrapElement(tag);
    },
    createElementNS(_ns, tag) {
      return wrapElement(tag);
    },
    createDocumentFragment() {
      return wrapElement("#fragment");
    },
    createTextNode(text) {
      return String(text);
    },
  };
  doc.body = doc.createElement("body");
  return doc;
}

function collectByClass(root, className) {
  const out = [];
  const walk = (node) => {
    if (!node || typeof node === "string") {
      return;
    }
    if (node.classList?.contains(className)) {
      out.push(node);
    }
    for (const child of node.childNodes ?? []) {
      walk(child);
    }
  };
  walk(root);
  return out;
}

function installRealObjectHost(doc, sandbox, listMod) {
  const viewHeaderSource = fs.readFileSync(path.join(staticDir, "view-header.js"), "utf8");
  sandbox.document = doc;
  sandbox.window = sandbox;
  sandbox.Element = FakeElement;
  sandbox.HTMLElement = FakeElement;
  sandbox.Node = FakeElement;
  sandbox.URLSearchParams = URLSearchParams;
  sandbox.AbortController = AbortController;
  sandbox.AbortSignal = AbortSignal;
  sandbox.performance = performance;
  sandbox.DOMParser = class {
    parseFromString() {
      return {
        body: { firstElementChild: doc.createElement("svg") },
        documentElement: doc.createElement("svg"),
      };
    }
  };
  global.DOMParser = sandbox.DOMParser;
  sandbox.requestAnimationFrame = (fn) => setImmediate(fn);
  sandbox.cancelAnimationFrame = (id) => clearImmediate(id);
  vm.runInContext(viewHeaderSource, sandbox, { filename: "view-header.js" });
  sandbox.metabrowser.ensureModule = async (name) => {
    if (name === "object-list") {
      return listMod;
    }
    throw new Error(`unexpected module ${name}`);
  };
  return sandbox.metabrowser;
}

function createSavedDataCoordinator() {
  /** @type {Set<() => void>} */
  const subs = new Set();
  return {
    reset: async () => {
      for (const fn of [...subs]) {
        fn();
      }
      return true;
    },
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    triggerReset() {
      for (const fn of [...subs]) {
        fn();
      }
    },
    subscriberCount() {
      return subs.size;
    },
  };
}

function makePullObject(number, overrides = {}) {
  return {
    type: "pull-request",
    id: String(number),
    href: `/pull/${number}`,
    title: `feat: pull ${number}`,
    updated_at: "2026-12-19T12:00:00Z",
    actor: {
      name: "ada",
      login: "ada",
      avatar_url: VALID_AVATAR,
      is_bot: false,
      contributor_id: "gh:ada",
    },
    number,
    state: "open",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    merged_at: null,
    base: { ref: "main", sha: null, repository: null },
    head: { ref: `feat/item-${number}`, sha: "a".repeat(40), repository: "octo/demo" },
    labels: [{ name: "bug", color: "d73a4a", description: "Bug" }],
    ...overrides,
  };
}

function makePullsEnvelope(state, rows, overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    list: state,
    fetched_at: "2026-12-19T12:00:00Z",
    checked_at: null,
    reader: "gh:ada",
    fresh_for_s: 60,
    probe_every_s: null,
    refreshing: false,
    last_refresh: {
      outcome: "succeeded",
      message: null,
      reset_at: null,
      at: "2026-12-19T12:00:00Z",
    },
    total: rows.length,
    repository_total: 3,
    filter_totals: { open: 2, closed: 1, all: 3 },
    count_at: "2026-12-19T12:00:00Z",
    catalog_fetched: rows.length,
    generation: "1:1",
    fetched: rows.length,
    complete: true,
    truncated: false,
    limit: 100,
    next_after: null,
    rows,
    ...overrides,
  };
}

function makeIssueObject(number, overrides = {}) {
  return {
    type: "issue",
    id: String(number),
    href: `/issue/${number}`,
    title: `fix: issue ${number}`,
    updated_at: "2026-12-19T12:00:00Z",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    actor: {
      name: "ada",
      login: "ada",
      avatar_url: VALID_AVATAR,
      is_bot: false,
      contributor_id: "gh:ada",
    },
    number,
    state: "open",
    state_reason: null,
    labels: [{ name: "bug", color: "d73a4a", description: "Bug" }],
    assignees: [{ name: "grace", login: "grace", avatar_url: VALID_AVATAR }],
    milestone: { title: "v1.0" },
    issue_type: { name: "Bug", color: "red", description: "Defect" },
    sub_issues: null,
    comments_count: 1,
    reactions_count: 0,
    ...overrides,
  };
}

function makeIssuesEnvelope(state, rows, overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    has_issues_enabled: true,
    list: state,
    refreshing: false,
    last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
    total: rows.length,
    matched: rows.length,
    repository_total: 3,
    filter_totals: { open: 2, closed: 1, all: 3 },
    facets: {
      authors: ["ada"],
      labels: [{ name: "bug", color: "d73a4a", description: "Bug" }],
      assignees: ["grace"],
      milestones: ["v1.0"],
      types: [{ name: "Bug", color: "red", description: "Defect" }],
    },
    catalog_fetched: 3,
    backfill_capped: false,
    complete: true,
    generation: "1:1",
    limit: 100,
    next_after: null,
    rows,
    ...overrides,
  };
}

function makeIssueDetailEnvelope(overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    number: 42,
    has_issues_enabled: true,
    fetched_at: "2026-12-24T11:55:00Z",
    verified_at: "2026-12-24T11:59:00Z",
    verified_by: "record",
    changed: false,
    record_revision: RECORD_REV,
    fresh_for_s: 300,
    probe_every_s: 60,
    refreshing: false,
    last_refresh: { outcome: "succeeded", at: "2026-12-24T11:55:00Z" },
    repository_labels: [{ name: "bug", color: "d73a4a", description: "Bug" }],
    labels_pending: false,
    record: {
      schema_version: 1,
      projection_version: 1,
      source: "https://github.com/octo/demo",
      number: 42,
      fetched_at: "2026-12-24T11:55:00Z",
      reader: "alice",
      etags: {},
      enriched: true,
      issue: {
        number: 42,
        title: "Surface retention issue detail",
        body: "```mermaid\ngraph TD\n  A-->B\n```",
        body_truncated: false,
        state: "open",
        state_reason: null,
        labels: [{ name: "bug", color: "d73a4a", description: "Bug" }],
        author: "alice",
        author_avatar_url: VALID_AVATAR,
        author_association: "owner",
        author_is_bot: false,
        assignees: [{ login: "bob", avatar_url: VALID_AVATAR }],
        milestone: { number: 1, title: "v1.0", state: "open", open_issues: 1, closed_issues: 2 },
        issue_type: { name: "Bug", color: "red", description: "Defect" },
        reactions: [],
        comments_count: 1,
        locked: false,
        active_lock_reason: null,
        pinned: false,
        last_edited_at: null,
        created_at: "2026-12-20T10:00:00Z",
        updated_at: "2026-12-24T11:50:00Z",
        closed_at: null,
        closed_by: null,
        closed_by_avatar_url: null,
        parent_issue: null,
        sub_issues: [],
        sub_issues_total: 0,
        sub_issues_completed: 0,
        linked_prs: [],
        participants: [{ login: "alice", avatar_url: VALID_AVATAR }],
        html_url: "https://github.com/octo/demo/issues/42",
      },
      comments: [
        {
          id: 501,
          author: "bob",
          author_avatar_url: VALID_AVATAR,
          author_association: "member",
          author_is_bot: false,
          body: "Anchored comment",
          body_truncated: false,
          reactions: [],
          last_edited_at: null,
          is_minimized: false,
          minimized_reason: null,
          html_url: "https://github.com/octo/demo/issues/42#issuecomment-501",
          created_at: "2026-12-21T09:00:00Z",
          updated_at: "2026-12-21T09:00:00Z",
        },
      ],
      truncated: { comments: false, text: false },
    },
    ...overrides,
  };
}

function makeResponse(status, body, headers = {}) {
  const map = new Map(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]));
  return {
    status,
    ok: status >= 200 && status < 300,
    headers: {
      get: (k) => map.get(String(k).toLowerCase()) ?? null,
    },
    async json() {
      return body;
    },
  };
}

async function runToolbarStep(chromeMod) {
  const doc = createDom();
  global.document = doc;
  const host = doc.createElement("div");
  let bindCalls = 0;
  let unbindCalls = 0;
  let lastAuthorMenuOpen = false;
  /** @type {Record<string, any> | null} */
  let boundHandlers = null;
  const changes = [];

  const mb = {
    filterControls: {
      groupHtml: (cfg) => `<div data-group="${cfg.key}">${cfg.value}</div>`,
      menuGroupHtml: (cfg) => {
        if (cfg.key === "author") {
          lastAuthorMenuOpen = Boolean(cfg.open);
        }
        return `<div data-menu="${cfg.key}" data-open="${Boolean(cfg.open)}"></div>`;
      },
      clearHtml: () => `<button data-clear="1"></button>`,
      bind(_root, handlers) {
        bindCalls += 1;
        boundHandlers = handlers;
        let active = true;
        return () => {
          if (active) {
            active = false;
            unbindCalls += 1;
            if (boundHandlers === handlers) {
              boundHandlers = null;
            }
          }
        };
      },
    },
  };

  const toolbar = chromeMod.mountListToolbar(host, {
    entity: "pull",
    query: chromeMod.defaultListQuery("pull"),
    facets: { authors: ["ada", "grace"] },
    mb,
    onChange(next) {
      changes.push(next);
    },
  });

  // Open a dropdown menu and start a debounced search timer.
  boundHandlers.onMenuToggle("author", true);
  assert.equal(lastAuthorMenuOpen, true);
  const searchInput = collectByClass(host, "github-list-search-input")[0];
  searchInput.value = "stale-typing";
  searchInput.dispatch("input");

  // Suspend twice (idempotent): cancels searchTimer, closes open menu, unbinds menus.
  toolbar.suspend();
  const unbindsAfterFirstSuspend = unbindCalls;
  toolbar.suspend();
  assert.equal(unbindCalls, unbindsAfterFirstSuspend);
  assert.equal(lastAuthorMenuOpen, false);
  assert.equal(bindCalls - unbindCalls, 0);

  // Waiting past debounce must not emit.
  await new Promise((r) => setTimeout(r, 230));
  const changesWhileSuspended = changes.length;

  // sync() and input/keydown are ignored while suspended.
  toolbar.sync({ ...chromeMod.defaultListQuery("pull"), q: "ignored" });
  const inputWhileSuspended = searchInput.value;
  searchInput.dispatch("keydown", { key: "Enter" });
  const changesAfterEnterSuspended = changes.length;

  // Resume twice (idempotent): re-binds menus and re-enables sync/input.
  toolbar.resume();
  const bindsAfterFirstResume = bindCalls;
  toolbar.resume();
  assert.equal(bindCalls, bindsAfterFirstResume);
  assert.equal(bindCalls - unbindCalls, 1);

  boundHandlers.onMenuPick("author", "ada");
  toolbar.sync({ ...chromeMod.defaultListQuery("pull"), author: "ada", q: "resumed" });
  const inputAfterResumeSync = searchInput.value;
  const authorAfterResumePick = changes[changes.length - 1]?.author ?? null;

  // Dispose from suspended state (idempotent) and verify resume is no-op afterwards.
  toolbar.suspend();
  toolbar.dispose();
  toolbar.dispose();
  toolbar.resume();

  return {
    step: "github-list-chrome toolbar suspend and resume",
    menuClosedOnSuspend: !lastAuthorMenuOpen,
    changesWhileSuspended,
    changesAfterEnterSuspended,
    inputWhileSuspended,
    inputAfterResumeSync,
    authorAfterResumePick,
    activeBindingsAfterDispose: bindCalls - unbindCalls,
  };
}

async function runPullsPageStep(pullsPageMod, listMod) {
  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  const intervals = new Set();
  let nextIntervalId = 1;
  const idleHandles = new Set();
  let nextIdleId = 1;
  const locationState = { pathname: "/pulls", search: "", hash: "" };

  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = {
    state: null,
    pushState(_s, _t, href) {
      const [p, qs = ""] = String(href).split("?");
      locationState.pathname = p;
      locationState.search = qs ? `?${qs}` : "";
    },
    replaceState() {},
  };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.setInterval = (_fn, _ms) => {
    const id = nextIntervalId++;
    intervals.add(id);
    return id;
  };
  sandbox.clearInterval = (id) => {
    intervals.delete(id);
  };
  let pullsFetchCount = 0;
  sandbox.METABROWSER_REPOSITORY_CONTEXT = { owner: "octo", name: "demo" };
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/pulls")) {
      pullsFetchCount += 1;
    }
    if (route.startsWith("/api/plugin/github/pulls?")) {
      const params = new URLSearchParams(route.split("?")[1] ?? "");
      if (params.get("state") === "closed" && params.get("q") === "perf") {
        return makeResponse(
          200,
          makePullsEnvelope("closed", [
            makePullObject(9, { state: "closed", title: "perf: fast surface retention" }),
          ]),
        );
      }
      if (params.get("state") === "closed") {
        return makeResponse(
          200,
          makePullsEnvelope("closed", [makePullObject(9, { state: "closed" })]),
        );
      }
      return makeResponse(200, makePullsEnvelope("open", [makePullObject(42), makePullObject(41)]));
    }
    if (route.startsWith("/api/plugin/github/pull-files-summary")) {
      return makeResponse(200, { source: "https://github.com/octo/demo", rows: [] });
    }
    if (route.startsWith("/api/plugin/github/pull-statuses")) {
      return makeResponse(200, { source: "https://github.com/octo/demo", rows: [] });
    }
    if (route.startsWith("/api/plugin/github/labels")) {
      return makeResponse(200, { state: "current", labels: [] });
    }
    return makeResponse(200, {});
  };

  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = createSavedDataCoordinator();
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  let retellCalls = 0;
  mb.retellAge = () => {
    retellCalls += 1;
  };
  mb.whenIdle = () => {
    const id = nextIdleId++;
    idleHandles.add(id);
    return () => {
      idleHandles.delete(id);
    };
  };
  mb.mountInfiniteScrollSentinel = () => ({ sync() {}, dispose() {} });
  mb.mountCounterpart = async () => {};

  let refreshRegistered = 0;
  let refreshReleased = 0;
  let tooltipRegistered = 0;
  let tooltipReleased = 0;
  let healthRegistered = 0;
  let healthReleased = 0;
  const origRegisterRefresh = mb.objects.registerRefreshPart.bind(mb.objects);
  const origRegisterTooltip = mb.objects.registerRefreshTooltip?.bind(mb.objects) ?? null;
  const origRegisterHealth = mb.objects.registerHealthProvider?.bind(mb.objects) ?? null;
  const pageMb = {
    ...mb,
    objects: {
      ...mb.objects,
      registerRefreshPart(name, fn) {
        if (name === "page") {
          refreshRegistered += 1;
        }
        const release = origRegisterRefresh(name, fn);
        let released = false;
        return () => {
          if (!released) {
            released = true;
            if (name === "page") {
              refreshReleased += 1;
            }
            release();
          }
        };
      },
      registerRefreshTooltip(name, fn) {
        if (name === "page") {
          tooltipRegistered += 1;
        }
        const release = origRegisterTooltip ? origRegisterTooltip(name, fn) : () => {};
        let released = false;
        return () => {
          if (!released) {
            released = true;
            if (name === "page") {
              tooltipReleased += 1;
            }
            release();
          }
        };
      },
      registerHealthProvider(name, fn) {
        if (name === "github-pulls") {
          healthRegistered += 1;
        }
        const release = origRegisterHealth ? origRegisterHealth(name, fn) : () => {};
        let released = false;
        return () => {
          if (!released) {
            released = true;
            if (name === "github-pulls") {
              healthReleased += 1;
            }
            release();
          }
        };
      },
    },
  };

  global.window = sandbox;
  global.document = doc;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.fetch = sandbox.fetch;

  const pane = doc.createElement("div");
  pane.id = "preview-pane";
  const host = doc.createElement("div");
  pane.append(host);
  doc.body.append(pane);

  const handle = pullsPageMod.mountPullsPage(host, {}, pageMb);
  await handle.ready;
  await settle();

  const rootBefore = host.childNodes[0];
  const initialItems = collectByClass(host, "mb-object-item");
  const firstRowBefore = initialItems[0];
  const initialNumbers = collectByClass(host, "github-pull-wide-number").map((n) => n.textContent);
  const scrollBeforeSuspend = pane.listenerCount("scroll");
  const refreshActiveInitial = refreshRegistered - refreshReleased;
  const tooltipActiveInitial = tooltipRegistered - tooltipReleased;
  const healthActiveInitial = healthRegistered - healthReleased;

  // Scroll down, then suspend (idempotently).
  pane.scrollTop = 320;
  handle.suspend();
  handle.suspend();

  const popstateWhileSuspended = winEvents.count("popstate");
  const scrollWhileSuspended = pane.listenerCount("scroll");
  const intervalsWhileSuspended = intervals.size;
  const idleHandlesWhileSuspended = idleHandles.size;
  const queryChangedSameUrl = handle.queryChanged();
  const focusWhileSuspended = winEvents.count("focus");
  const pageshowWhileSuspended = winEvents.count("pageshow");
  const visibilityWhileSuspended = doc.listenerCount("visibilitychange");
  const onlineWhileSuspended = winEvents.count("online");
  const offlineWhileSuspended = winEvents.count("offline");
  const refreshActiveWhileSuspended = refreshRegistered - refreshReleased;
  const tooltipActiveWhileSuspended = tooltipRegistered - tooltipReleased;
  const healthActiveWhileSuspended = healthRegistered - healthReleased;

  // Wake events and popstate while suspended must be completely ignored.
  const fetchesBeforeSuspendedEvents = pullsFetchCount;
  locationState.search = "?state=closed";
  winEvents.dispatch("popstate");
  winEvents.dispatch("focus");
  winEvents.dispatch("pageshow");
  doc.dispatch("visibilitychange");
  winEvents.dispatch("online");
  winEvents.dispatch("metabrowser:connectivity");
  await settle(4);
  const fetchesFromSuspendedWakeEvents = pullsFetchCount - fetchesBeforeSuspendedEvents;
  const numbersWhileSuspended = collectByClass(host, "github-pull-wide-number").map(
    (n) => n.textContent,
  );

  // Another surface registering and releasing `"page"` while `/pulls` is suspended
  // must not disturb `/pulls` when it resumes.
  const otherPageRelease = pageMb.objects.registerRefreshPart("page", () => Promise.resolve());
  otherPageRelease();

  // Resume with the SAME query: preserves DOM identity and scrollTop, and re-registers
  // listeners + `"page"` refresh/tooltip + `"github-pulls"` health provider cleanly.
  locationState.search = "";
  const retellsBeforeResume = retellCalls;
  handle.resume();
  handle.resume();
  await settle();

  const sameQueryPreservedRoot = host.childNodes[0] === rootBefore;
  const sameQueryPreservedRow = collectByClass(host, "mb-object-item")[0] === firstRowBefore;
  const sameQueryPreservedScroll = pane.scrollTop;
  const popstateAfterResume = winEvents.count("popstate");
  const scrollAfterResume = pane.listenerCount("scroll");
  const intervalsAfterResume = intervals.size;
  const focusAfterResume = winEvents.count("focus");
  const pageshowAfterResume = winEvents.count("pageshow");
  const visibilityAfterResume = doc.listenerCount("visibilitychange");
  const refreshActiveAfterResume = refreshRegistered - refreshReleased;
  const tooltipActiveAfterResume = tooltipRegistered - tooltipReleased;
  const healthActiveAfterResume = healthRegistered - healthReleased;

  // `pageshow` while document is hidden must respect the `isVisible()` guard.
  doc.visibilityState = "hidden";
  const fetchesBeforeHiddenPageshow = pullsFetchCount;
  winEvents.dispatch("pageshow");
  await settle(4);
  const hiddenPageshowFetches = pullsFetchCount - fetchesBeforeHiddenPageshow;
  doc.visibilityState = "visible";

  // Suspend again, change URL query params, check queryChanged(), then resume.
  pane.scrollTop = 440;
  handle.suspend();
  locationState.search = "?state=closed&q=perf";
  const queryChangedAfterUrlChange = handle.queryChanged();
  handle.resume();
  await settle();

  const reconciledNumbers = collectByClass(host, "github-pull-wide-number").map(
    (n) => n.textContent,
  );
  const scrollAfterQueryChange = pane.scrollTop;
  const queryChangedAfterReconcile = handle.queryChanged();
  const rootPreservedAfterQueryChange = host.childNodes[0] === rootBefore;

  // Dispose twice from suspended state.
  handle.suspend();
  const refreshReleasedBeforeDispose = refreshReleased;
  handle.dispose();
  handle.dispose();

  return {
    step: "pulls-page suspend, resume, and URL query-param reconciliation",
    initialNumbers,
    popstateWhileSuspended,
    scrollBeforeSuspend,
    scrollWhileSuspended,
    intervalsWhileSuspended,
    idleHandlesWhileSuspended,
    queryChangedSameUrl,
    refreshActiveInitial,
    tooltipActiveInitial,
    healthActiveInitial,
    focusWhileSuspended,
    pageshowWhileSuspended,
    visibilityWhileSuspended,
    onlineWhileSuspended,
    offlineWhileSuspended,
    refreshActiveWhileSuspended,
    tooltipActiveWhileSuspended,
    healthActiveWhileSuspended,
    fetchesFromSuspendedWakeEvents,
    numbersWhileSuspended,
    sameQueryPreservedRoot,
    sameQueryPreservedRow,
    sameQueryPreservedScroll,
    popstateAfterResume,
    scrollAfterResume,
    intervalsAfterResume,
    focusAfterResume,
    pageshowAfterResume,
    visibilityAfterResume,
    refreshActiveAfterResume,
    tooltipActiveAfterResume,
    healthActiveAfterResume,
    hiddenPageshowFetches,
    retelledOnResume: retellCalls >= retellsBeforeResume,
    queryChangedAfterUrlChange,
    reconciledNumbers,
    scrollAfterQueryChange,
    queryChangedAfterReconcile,
    rootPreservedAfterQueryChange,
    refreshReleasedDeltaOnDisposeFromSuspended: refreshReleased - refreshReleasedBeforeDispose,
    refreshActiveAfterDispose: refreshRegistered - refreshReleased,
    tooltipActiveAfterDispose: tooltipRegistered - tooltipReleased,
    healthActiveAfterDispose: healthRegistered - healthReleased,
    focusAfterDispose: winEvents.count("focus"),
    pageshowAfterDispose: winEvents.count("pageshow"),
    visibilityAfterDispose: doc.listenerCount("visibilitychange"),
    emptyAfterDispose: host.childNodes.length === 0,
    intervalsAfterDispose: intervals.size,
    popstateAfterDispose: winEvents.count("popstate"),
    scrollAfterDispose: pane.listenerCount("scroll"),
  };
}

async function runIssuesPageStep(issuesPageMod, listMod) {
  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  const intervals = new Set();
  let nextIntervalId = 1;
  const locationState = { pathname: "/issues", search: "", hash: "" };

  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = {
    state: null,
    pushState(_s, _t, href) {
      const [p, qs = ""] = String(href).split("?");
      locationState.pathname = p;
      locationState.search = qs ? `?${qs}` : "";
    },
    replaceState() {},
  };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.setInterval = (_fn, _ms) => {
    const id = nextIntervalId++;
    intervals.add(id);
    return id;
  };
  sandbox.clearInterval = (id) => {
    intervals.delete(id);
  };
  sandbox.METABROWSER_REPOSITORY_CONTEXT = { owner: "octo", name: "demo" };
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/issues?")) {
      const params = new URLSearchParams(route.split("?")[1] ?? "");
      if (params.get("state") === "closed" && params.get("q") === "perf") {
        return makeResponse(
          200,
          makeIssuesEnvelope("closed", [
            makeIssueObject(8, { state: "closed", title: "perf: retained issues list" }),
          ]),
        );
      }
      if (params.get("state") === "closed") {
        return makeResponse(
          200,
          makeIssuesEnvelope("closed", [makeIssueObject(8, { state: "closed" })]),
        );
      }
      return makeResponse(
        200,
        makeIssuesEnvelope("open", [makeIssueObject(10), makeIssueObject(9)]),
      );
    }
    return makeResponse(200, {});
  };

  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = createSavedDataCoordinator();
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  mb.retellAge = () => {};
  mb.mountInfiniteScrollSentinel = () => ({ sync() {}, dispose() {} });
  mb.mountCounterpart = async () => {};
  mb.errors = {
    withRequestDeadline: (fn, opts) => fn(opts?.owner),
  };

  let refreshRegistered = 0;
  let refreshReleased = 0;
  const origRegister = mb.objects.registerRefreshPart.bind(mb.objects);
  const pageMb = {
    ...mb,
    objects: {
      ...mb.objects,
      registerRefreshPart(name, fn) {
        if (name === "page") {
          refreshRegistered += 1;
        }
        const release = origRegister(name, fn);
        let released = false;
        return () => {
          if (!released) {
            released = true;
            if (name === "page") {
              refreshReleased += 1;
            }
            release();
          }
        };
      },
    },
  };

  global.window = sandbox;
  global.document = doc;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.fetch = sandbox.fetch;

  const pane = doc.createElement("div");
  pane.id = "preview-pane";
  const host = doc.createElement("div");
  pane.append(host);
  doc.body.append(pane);

  const handle = issuesPageMod.mountIssuesPage(host, {}, pageMb);
  await handle.ready;
  await settle();

  const rootBefore = host.childNodes[0];
  const firstRowBefore = collectByClass(host, "mb-object-item")[0];
  const initialNumbers = collectByClass(host, "github-issue-wide-number").map((n) => n.textContent);
  const refreshActiveInitial = refreshRegistered - refreshReleased;
  const scrollBeforeSuspend = pane.listenerCount("scroll");

  // Suspend twice (idempotent).
  pane.scrollTop = 260;
  handle.suspend();
  handle.suspend();

  const refreshActiveWhileSuspended = refreshRegistered - refreshReleased;
  const visibilityWhileSuspended = doc.listenerCount("visibilitychange");
  const popstateWhileSuspended = winEvents.count("popstate");
  const scrollWhileSuspended = pane.listenerCount("scroll");
  const intervalsWhileSuspended = intervals.size;
  const queryChangedSameUrl = handle.queryChanged();

  // Resume twice with unchanged URL.
  handle.resume();
  handle.resume();
  await settle();

  const refreshActiveAfterResume = refreshRegistered - refreshReleased;
  const scrollAfterResume = pane.listenerCount("scroll");
  const sameQueryPreservedRoot = host.childNodes[0] === rootBefore;
  const sameQueryPreservedRow = collectByClass(host, "mb-object-item")[0] === firstRowBefore;
  const sameQueryPreservedScroll = pane.scrollTop;

  // Suspend, change URL query params including density, then resume.
  pane.scrollTop = 500;
  handle.suspend();
  locationState.search = "?state=closed&q=perf&density=compact";
  const queryChangedAfterUrlChange = handle.queryChanged();
  handle.resume();
  await settle();

  const reconciledNumbers = collectByClass(host, "github-issue-wide-number").map(
    (n) => n.textContent,
  );
  const scrollAfterQueryChange = pane.scrollTop;
  const densityAfterQueryChange = rootBefore.dataset.density;
  const queryChangedAfterReconcile = handle.queryChanged();

  // Dispose twice from suspended state.
  handle.suspend();
  const releasedBeforeDispose = refreshReleased;
  handle.dispose();
  handle.dispose();

  return {
    step: "issues-page suspend, resume, query reconciliation, and refresh-part lifecycle",
    initialNumbers,
    refreshActiveInitial,
    refreshActiveWhileSuspended,
    refreshActiveAfterResume,
    visibilityWhileSuspended,
    popstateWhileSuspended,
    scrollBeforeSuspend,
    scrollWhileSuspended,
    scrollAfterResume,
    intervalsWhileSuspended,
    queryChangedSameUrl,
    sameQueryPreservedRoot,
    sameQueryPreservedRow,
    sameQueryPreservedScroll,
    queryChangedAfterUrlChange,
    reconciledNumbers,
    scrollAfterQueryChange,
    densityAfterQueryChange,
    queryChangedAfterReconcile,
    refreshReleasedDeltaOnDisposeFromSuspended: refreshReleased - releasedBeforeDispose,
    refreshActiveAfterDispose: refreshRegistered - refreshReleased,
    emptyAfterDispose: host.childNodes.length === 0,
    intervalsAfterDispose: intervals.size,
  };
}

async function runIssuePageStep(issuePageMod, listMod) {
  // Part A: Pure createIssueController savedData + pause/resume invariants.
  let now = NOW_MS;
  const savedDataA = createSavedDataCoordinator();
  /** @type {Array<{method: string, route: string, etag: string | null}>} */
  const controllerRequests = [];
  const timers = new Map();
  let nextTimerId = 1;
  let currentEtag = "etag-1";

  const ctrl = issuePageMod.createIssueController(
    {
      savedData: savedDataA,
      async request(method, route, options = {}) {
        controllerRequests.push({ method, route, etag: options.etag ?? null });
        if (method === "GET" && route.startsWith("/api/plugin/github/issue?")) {
          return {
            status: 200,
            etag: currentEtag,
            body: makeIssueDetailEnvelope({
              verified_at: new Date(now).toISOString(),
            }),
          };
        }
        return { status: 200, etag: null, body: {} };
      },
      schedule(cb, ms) {
        const id = nextTimerId++;
        timers.set(id, { cb, ms });
        return id;
      },
      cancel(id) {
        timers.delete(id);
      },
      now: () => now,
      isVisible: () => true,
      render() {},
      renderMarkdown() {},
    },
    { number: 42 },
  );

  ctrl.start();
  await settle(6);
  const requestsAfterStart = controllerRequests.length;

  // Active savedData reset immediately clears etag and re-polls with etag: null.
  currentEtag = "etag-2";
  savedDataA.triggerReset();
  await settle(6);
  const activeResetRequest = controllerRequests[controllerRequests.length - 1];

  // Pause clears poll timers; savedData reset while paused stays quiet until resume().
  ctrl.pause();
  ctrl.pause();
  const timersWhilePaused = timers.size;
  const requestsBeforePausedReset = controllerRequests.length;
  currentEtag = "etag-3";
  savedDataA.triggerReset();
  await settle(6);
  const requestsAfterPausedReset = controllerRequests.length;

  // Resume fires immediate poll with etag: null because dirty from savedData reset.
  ctrl.resume();
  ctrl.resume();
  await settle(6);
  const resumeDirtyRequest = controllerRequests[controllerRequests.length - 1];

  // Fresh pause/resume within fresh_for_s (300s) does not re-poll immediately.
  ctrl.pause();
  now += 5_000;
  const requestsBeforeFreshResume = controllerRequests.length;
  ctrl.resume();
  await settle(6);
  const requestsAfterFreshResume = controllerRequests.length;

  // Stale pause/resume past fresh_for_s (300s) quietly re-polls.
  ctrl.pause();
  now += 400_000;
  const requestsBeforeStaleResume = controllerRequests.length;
  ctrl.resume();
  await settle(6);
  const requestsAfterStaleResume = controllerRequests.length;

  ctrl.dispose();
  ctrl.dispose();
  const savedDataSubsAfterCtrlDispose = savedDataA.subscriberCount();

  // Part B: mountIssuePage DOM retention, theme reconciliation, hash scroll, single disposal.
  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  const savedDataB = createSavedDataCoordinator();
  const locationState = { pathname: "/issue/42", search: "", hash: "" };

  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = {
    state: null,
    pushState() {},
    replaceState() {},
  };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.MetabrowserInertHtml = {
    sanitizeHtml: (html) => html,
    kpressProse(html, ownerDoc) {
      const wrap = ownerDoc.createElement("div");
      if (String(html).includes("mermaid")) {
        const pre = ownerDoc.createElement("pre");
        pre.setAttribute("lang", "mermaid");
        pre.textContent = "graph TD\n A-->B";
        wrap.append(pre);
      } else {
        wrap.textContent = String(html);
      }
      return wrap;
    },
  };
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/issue?")) {
      return makeResponse(200, makeIssueDetailEnvelope(), { etag: "dom-e1" });
    }
    if (route.startsWith("/api/plugin/github/issue-markdown?")) {
      const params = new URLSearchParams(route.split("?")[1] ?? "");
      const part = params.get("part") ?? "";
      return makeResponse(200, {
        html: part === "body" ? '<pre lang="mermaid">graph TD</pre>' : "<p>Anchored comment</p>",
        assets: null,
      });
    }
    if (route.startsWith("/api/plugin/github/issue-timeline")) {
      return makeResponse(200, { state: "unavailable" });
    }
    return makeResponse(200, {});
  };

  let diagramDraws = 0;
  let diagramSuspends = 0;
  let diagramResumes = 0;
  let diagramDisposes = 0;
  /** @type {string[]} */
  const diagramEvents = [];
  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = savedDataB;
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  mb.retellAge = () => {};
  mb.ensureAsset = async () => {};
  mb.loadKpressAssets = async () => {};
  mb.loadRepositoryLinks = async () => null;
  mb.mountCounterpart = async () => {};
  mb.errors = {
    withRequestDeadline: (fn, opts) => fn(opts?.owner),
  };
  mb.plugins = {
    async load(name) {
      if (name === "markdown") {
        return {
          drawDiagrams() {
            diagramDraws += 1;
            diagramEvents.push("draw");
            let disposed = false;
            return {
              suspend() {
                if (!disposed) {
                  diagramSuspends += 1;
                  diagramEvents.push("suspend");
                }
              },
              resume() {
                if (!disposed) {
                  diagramResumes += 1;
                  diagramEvents.push("resume");
                }
              },
              dispose() {
                if (!disposed) {
                  disposed = true;
                  diagramDisposes += 1;
                  diagramEvents.push("dispose");
                }
              },
            };
          },
        };
      }
      return {};
    },
  };

  global.window = sandbox;
  global.document = doc;
  global.navigator = sandbox.navigator;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.fetch = sandbox.fetch;

  const host = doc.createElement("div");
  doc.body.append(host);

  const handle = issuePageMod.mountIssuePage(host, { number: 42 }, mb);
  await handle.ready;
  await settle();

  const descSlotBefore = collectByClass(host, "github-pull-text").find(
    (el) => el.getAttribute("data-part") === "body",
  );
  const railSlotBefore = collectByClass(host, "github-rail-slot")[0];
  const railChildBefore = railSlotBefore?.firstChild ?? null;
  const drawsInitial = diagramDraws;
  const suspendsInitial = diagramSuspends;
  const resumesInitial = diagramResumes;
  const disposesInitial = diagramDisposes;

  // Suspend twice (idempotent): detaches session listeners, suspends diagrams, preserves DOM + rail.
  handle.suspend();
  handle.suspend();
  const visibilityWhileSuspended = doc.listenerCount("visibilitychange");
  const hashchangeWhileSuspended = winEvents.count("hashchange");
  const onlineWhileSuspended = winEvents.count("online");
  const suspendsAfterFirstSuspend = diagramSuspends;
  const disposesWhileSuspended = diagramDisposes;

  // Resume without theme change: re-attaches listeners, resumes diagrams without redraw.
  handle.resume({ themeEpochChanged: false });
  handle.resume({ themeEpochChanged: false });
  await settle();
  const drawsAfterSameThemeResume = diagramDraws;
  const resumesAfterSameThemeResume = diagramResumes;
  const descSlotPreserved =
    collectByClass(host, "github-pull-text").find(
      (el) => el.getAttribute("data-part") === "body",
    ) === descSlotBefore;
  const railChildPreserved = railSlotBefore?.firstChild === railChildBefore;
  const hashchangeAfterResume = winEvents.count("hashchange");

  // Suspend, then resume WITH themeEpochChanged and a comment fragment hash.
  handle.suspend();
  const suspendsAfterSecondSuspend = diagramSuspends;
  const eventCountBeforeThemeResume = diagramEvents.length;
  locationState.hash = "#issuecomment-501";
  doc.lastScrolledIntoView = null;
  handle.resume({ themeEpochChanged: true });
  await settle();
  const drawsAfterThemeChange = diagramDraws;
  const resumesAfterThemeChange = diagramResumes;
  const disposesAfterThemeChange = diagramDisposes;
  const themeResumeEvents = diagramEvents.slice(eventCountBeforeThemeResume);
  const scrolledAnchorId =
    doc.lastScrolledIntoView?.id || doc.lastScrolledIntoView?.getAttribute?.("id") || null;

  // Terminal single disposal from suspended state.
  handle.suspend();
  handle.dispose();
  handle.dispose();
  const savedDataSubsAfterFirstDispose = savedDataB.subscriberCount();

  // Mounting and disposing a second page against the same savedGitHubData leaks 0 subscriptions:
  // only the single WeakSet-deduped persistent `issueKeep` listener remains bound.
  const host2 = doc.createElement("div");
  const handle2 = issuePageMod.mountIssuePage(host2, { number: 42 }, mb);
  handle2.dispose();
  const savedDataSubsAfterSecondDispose = savedDataB.subscriberCount();

  return {
    step: "issue-page suspend, resume, savedGitHubData reset, and single disposal",
    controller: {
      requestsAfterStart,
      activeResetEtag: activeResetRequest?.etag,
      timersWhilePaused,
      pausedResetWasQuiet: requestsAfterPausedReset === requestsBeforePausedReset,
      resumeDirtyEtag: resumeDirtyRequest?.etag,
      resumeDirtyPolled: controllerRequests.length > requestsAfterPausedReset,
      freshResumeSkippedImmediatePoll: requestsAfterFreshResume === requestsBeforeFreshResume,
      staleResumePolled: requestsAfterStaleResume > requestsBeforeStaleResume,
      savedDataSubsAfterCtrlDispose,
    },
    dom: {
      drawsInitial,
      suspendsInitial,
      resumesInitial,
      disposesInitial,
      visibilityWhileSuspended,
      hashchangeWhileSuspended,
      onlineWhileSuspended,
      suspendsAfterFirstSuspend,
      disposesWhileSuspended,
      drawsAfterSameThemeResume,
      resumesAfterSameThemeResume,
      descSlotPreserved,
      railChildPreserved,
      hashchangeAfterResume,
      suspendsAfterSecondSuspend,
      drawsAfterThemeChange,
      resumesAfterThemeChange,
      disposesAfterThemeChange,
      themeResumeEvents,
      scrolledAnchorId,
      diagramsBalancedAfterDispose: diagramDraws === diagramDisposes && diagramDraws === 2,
      savedDataSubsAfterDispose: savedDataSubsAfterFirstDispose,
      savedDataSubsAfterSecondDispose,
      hashchangeAfterDispose: winEvents.count("hashchange"),
    },
  };
}

async function runIssuesPagePendingPanelHandoffStep(issuesPageMod, issuesPanelMod, listMod) {
  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  const intervals = new Set();
  let nextIntervalId = 1;
  const locationState = { pathname: "/issues", search: "", hash: "" };

  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = {
    state: null,
    pushState(_s, _t, href) {
      const [p, qs = ""] = String(href).split("?");
      locationState.pathname = p;
      locationState.search = qs ? `?${qs}` : "";
    },
    replaceState() {},
  };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.setInterval = (_fn, _ms) => {
    const id = nextIntervalId++;
    intervals.add(id);
    return id;
  };
  sandbox.clearInterval = (id) => {
    intervals.delete(id);
  };
  sandbox.METABROWSER_REPOSITORY_CONTEXT = { owner: "octo", name: "demo" };

  let holdPanelFetch = false;
  /** @type {((response: ReturnType<typeof makeResponse>) => void) | null} */
  let resolvePanelFetch = null;
  const nextClosedRows = [makeIssueObject(30, { state: "closed" })];
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/issues?")) {
      const params = new URLSearchParams(route.split("?")[1] ?? "");
      if (holdPanelFetch && params.get("state") === "open") {
        holdPanelFetch = false;
        return await new Promise((resolve) => {
          resolvePanelFetch = resolve;
        });
      }
      if (params.get("state") === "closed") {
        return makeResponse(200, makeIssuesEnvelope("closed", nextClosedRows));
      }
      return makeResponse(
        200,
        makeIssuesEnvelope("open", [makeIssueObject(10), makeIssueObject(9)]),
      );
    }
    return makeResponse(200, {});
  };

  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = createSavedDataCoordinator();
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  mb.retellAge = () => {};
  mb.mountInfiniteScrollSentinel = () => ({ sync() {}, dispose() {} });
  mb.mountCounterpart = async () => {};
  mb.errors = {
    withRequestDeadline: (fn, opts) => fn(opts?.owner),
  };

  global.window = sandbox;
  global.document = doc;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.fetch = sandbox.fetch;

  const pane = doc.createElement("div");
  pane.id = "preview-pane";
  const host = doc.createElement("div");
  pane.append(host);
  doc.body.append(pane);

  // Cold mount `/issues` with standalone controller, then suspend.
  const handle = issuesPageMod.mountIssuesPage(host, {}, mb);
  await handle.ready;
  await settle();
  const initialNumbers = collectByClass(host, "github-issue-wide-number").map((n) => n.textContent);

  handle.suspend();

  // While `/issues` is suspended, mount the Issues sidebar panel with its initial fetch pending.
  holdPanelFetch = true;
  const panelHost = doc.createElement("div");
  const toolbarEl = doc.createElement("div");
  const metadataEl = doc.createElement("div");
  doc.body.append(panelHost);
  const panelHandle = issuesPanelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: toolbarEl,
        metadata: metadataEl,
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    mb,
  );
  await settle(4);

  // Resume `/issues` while the sidebar panel is still pending: retains standalone rows.
  handle.resume();
  await settle(4);
  const numbersWhilePanelPending = collectByClass(host, "github-issue-wide-number").map(
    (n) => n.textContent,
  );

  // Complete the pending sidebar panel load: async handoff must dispose standalone AND
  // rebind `/issues` to the live sidebar panel controller.
  assert.ok(resolvePanelFetch !== null, "expected deferred sidebar panel fetch");
  resolvePanelFetch(
    makeResponse(200, makeIssuesEnvelope("open", [makeIssueObject(25), makeIssueObject(24)])),
  );
  await settle();
  const numbersAfterAsyncHandoff = collectByClass(host, "github-issue-wide-number").map(
    (n) => n.textContent,
  );

  // A subsequent live update driven by the sidebar panel must propagate into `/issues`,
  // proving `/issues` is bound to the live panel controller rather than a disposed standalone.
  panelHandle.setFilter("closed");
  await settle();
  const numbersAfterLivePanelUpdate = collectByClass(host, "github-issue-wide-number").map(
    (n) => n.textContent,
  );

  panelHandle.dispose();
  handle.dispose();

  return {
    step: "issues-page resume with pending sidebar panel completes async handoff cleanly",
    initialNumbers,
    numbersWhilePanelPending,
    numbersAfterAsyncHandoff,
    numbersAfterLivePanelUpdate,
    emptyAfterDispose: host.childNodes.length === 0,
  };
}

function loadStaticScriptInto(sandbox, filename) {
  const filePath = path.join(staticDir, filename);
  vm.runInContext(fs.readFileSync(filePath, "utf8"), sandbox, { filename });
}

async function runDiscussionBudgetStep(issuePageMod, pullPageMod, listMod) {
  const { sandbox, doc, mb, envelope: pull, locationState } = createDetailEnvironment(listMod);
  sandbox.document = doc;
  loadStaticScriptInto(sandbox, "surface-store.js");
  loadStaticScriptInto(sandbox, "pull-route.js");
  loadStaticScriptInto(sandbox, "issue-route.js");
  const pane = doc.createElement("div");
  pane.id = "preview-pane";
  doc.body.append(pane);

  // Keep DOM and host counts below their limits. Only the discussion bytes can evict.
  const chars = 256 * 1024;
  const budgets = { maxRetainedRawBytes: 5 * chars, maxSingleSurfaceRawBytes: 3 * chars };
  const store = sandbox.MetabrowserSurfaceStore.create({ pane, budgets });
  const fallback = sandbox.fetch;
  const detail = (kind, number, size) => {
    const env = kind === "issue" ? makeIssueDetailEnvelope() : structuredClone(pull);
    env.number = number;
    env.record.number = number;
    env.record[kind].number = number;
    const comments = kind === "issue" ? env.record.comments : env.record.review_comments;
    comments[0].body = String(number).padEnd(size, "語");
    return env;
  };
  sandbox.fetch = async (url, options) => {
    const match = /^\/api\/plugin\/github\/(issue|pull)\?number=(\d+)/.exec(url);
    if (match) {
      return makeResponse(200, detail(match[1], Number(match[2]), chars));
    }
    if (url === "/api/plugin/github/issue-refresh") {
      const env = detail("issue", JSON.parse(options.body).number, 2 * chars);
      env.record_revision = "b".repeat(64);
      return makeResponse(200, { issue: env });
    }
    return fallback(url, options);
  };
  global.fetch = sandbox.fetch;
  const mounts = {};
  for (const [kind, route, render] of [
    ["issue", sandbox.MetabrowserIssueRoute, issuePageMod.mountIssuePage],
    ["pull", sandbox.MetabrowserPullRoute, pullPageMod.mountPullPage],
  ]) {
    mounts[kind] = route.createViewMount({
      sdk: {
        ensureKindAssets: async () => {},
        getRegisteredView: () => ({ render: (host, ctx) => render(host, ctx, mb) }),
      },
      isCurrent: () => true,
      beginNavigation: () => store.stats().activeKey !== null,
      endNavigation() {},
      getSurfaceStore: () => store,
      renderNode(node) {
        const wrapper = doc.createElement("div");
        wrapper.className = "preview-surface-host";
        wrapper.append(node);
        pane.replaceChildren(wrapper);
      },
      showLoadFailure() {
        assert.fail("discussion failed to mount");
      },
    });
  }
  const counts = [];
  const chargedKiB = [];
  try {
    for (let i = 1; i <= 5; i += 1) {
      const kind = i % 2 ? "issue" : "pull";
      locationState.pathname = `/${kind}/${i}`;
      const mount = mounts[kind];
      const handle = await mount(i, kind === "issue" ? kind : "pull-request", {
        number: i,
        tab: "",
        open() {},
      });
      await handle.ready;
      await settle();
      const entry = store.acquire(`${kind}:${i}`);
      assert.ok(entry.weight.rawPayloadBytes >= 2 * chars, `uncharged ${kind} response`);
      assert.ok(store.stats().totalRawPayloadBytes <= budgets.maxRetainedRawBytes);
      chargedKiB.push(Math.floor(entry.weight.rawPayloadBytes / 1024));
      counts.push(store.stats().totalSurfaces);
      if (i === 5) {
        handle.refresh();
        await settle();
        assert.ok(entry.weight.rawPayloadBytes > budgets.maxSingleSurfaceRawBytes);
      }
    }
    assert.deepEqual(counts, [1, 2, 2, 2, 2]);
    store.suspendActive("leave");
    assert.equal(store.acquire("issue:5"), null);
    return { chargedKiB, counts, oversizedDisposed: store.stats().totalSurfaces === 0 };
  } finally {
    store.disposeAll();
  }
}

function createDetailEnvironment(listMod) {
  const recordedPulls = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-pull-page-responses.json"), "utf8"),
  );
  const envelope = structuredClone(recordedPulls.current.body);
  envelope.number = 7;
  envelope.record.pull.number = 7;
  envelope.record.pull.body = "```mermaid\ngraph TD\n  A-->B\n```";
  envelope.record_revision = RECORD_REV;
  envelope.comparison_route = null;
  envelope.record.comparison = null;
  envelope.record.unavailable = { ...(envelope.record.unavailable ?? {}), comparison: "no_store" };

  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  loadStaticScriptInto(sandbox, "navigation.js");
  loadStaticScriptInto(sandbox, "git-path.js");
  const locationState = { pathname: "/pull/7", search: "", hash: "" };
  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = { state: null, pushState() {}, replaceState() {} };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  sandbox.IntersectionObserver = class {
    constructor(callback) {
      this._callback = callback;
    }
    observe(target) {
      queueMicrotask(() => {
        this._callback([{ target, isIntersecting: true }]);
      });
    }
    unobserve() {}
    disconnect() {}
  };
  sandbox.MetabrowserInertHtml = {
    sanitizeHtml: (html) => html,
    kpressProse(html, ownerDoc) {
      const wrap = (ownerDoc ?? doc).createElement("div");
      wrap.classList.add("kpress-prose");
      if (String(html).includes("mermaid")) {
        const pre = (ownerDoc ?? doc).createElement("pre");
        pre.setAttribute("lang", "mermaid");
        pre.textContent = "graph TD\n A-->B";
        wrap.append(pre);
      } else {
        wrap.textContent = String(html);
      }
      return wrap;
    },
  };
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/pull?")) {
      return makeResponse(200, envelope, { etag: "pr-e1" });
    }
    if (route.startsWith("/api/plugin/github/pull-markdown?")) {
      const params = new URLSearchParams(route.split("?")[1] ?? "");
      const part = params.get("part") ?? "";
      return makeResponse(200, {
        record_revision: RECORD_REV,
        html: part === "body" ? '<pre lang="mermaid">graph TD</pre>' : "<p>Comment</p>",
        assets: null,
      });
    }
    if (route.startsWith("/api/plugin/github/stacks")) {
      return makeResponse(200, { state: "current", source: envelope.source, stacks: [] });
    }
    if (route.startsWith("/api/plugin/github/pull-timeline")) {
      return makeResponse(200, { state: "unavailable" });
    }
    return makeResponse(200, {});
  };

  /** @type {string[]} */
  const diagramEvents = [];
  let diagramDraws = 0;
  let diagramDisposes = 0;
  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = createSavedDataCoordinator();
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  mb.retellAge = () => {};
  mb.ensureAsset = async () => {};
  mb.loadKpressAssets = async () => {};
  mb.loadRepositoryLinks = async () => null;
  mb.mountCounterpart = async () => {};
  mb.disposePreviews = () => {};
  mb.errors = {
    withRequestDeadline: (fn, opts) => fn(opts?.owner),
    waitForSignal: () => Promise.resolve(),
  };
  mb.plugins = {
    async load(name) {
      if (name === "markdown") {
        return {
          drawDiagrams() {
            diagramDraws += 1;
            diagramEvents.push("draw");
            let disposed = false;
            return {
              suspend() {
                if (!disposed) {
                  diagramEvents.push("suspend");
                }
              },
              resume() {
                if (!disposed) {
                  diagramEvents.push("resume");
                }
              },
              dispose() {
                if (!disposed) {
                  disposed = true;
                  diagramDisposes += 1;
                  diagramEvents.push("dispose");
                }
              },
            };
          },
        };
      }
      return {};
    },
  };

  global.window = sandbox;
  global.document = doc;
  global.navigator = sandbox.navigator;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.Node = FakeElement;
  global.ResizeObserver = sandbox.ResizeObserver;
  global.IntersectionObserver = sandbox.IntersectionObserver;
  global.fetch = sandbox.fetch;

  return {
    sandbox,
    mb,
    doc,
    envelope,
    locationState,
    diagramEvents,
    diagramsBalanced: () => diagramDraws === diagramDisposes && diagramDraws === 2,
  };
}

async function runPullPageDiagramAndThemeStep(pullPageMod, listMod) {
  const { doc, mb, locationState, diagramEvents, diagramsBalanced } =
    createDetailEnvironment(listMod);
  const host = doc.createElement("div");
  doc.body.append(host);
  const handle = pullPageMod.mountPullPage(
    host,
    {
      number: 7,
      tab: "",
      open(route) {
        locationState.pathname = route.tab
          ? `/pull/${route.number}/${route.tab}`
          : `/pull/${route.number}`;
        handle.setTab(route.tab);
      },
    },
    mb,
  );
  await handle.ready;
  await settle(24);
  const eventsAfterInitial = [...diagramEvents];

  // D1: Switching to `checks` sub-tab must suspend Conversation's Mermaid diagrams.
  const eventsBeforeSwitchToChecks = diagramEvents.length;
  locationState.pathname = "/pull/7/checks";
  handle.setTab("checks");
  await settle(8);
  const eventsOnSwitchToChecks = diagramEvents.slice(eventsBeforeSwitchToChecks);

  // Returning to Conversation resumes the suspended diagram without redrawing.
  const eventsBeforeReturnToConv = diagramEvents.length;
  locationState.pathname = "/pull/7";
  handle.setTab("");
  await settle(8);
  const eventsOnReturnToConv = diagramEvents.slice(eventsBeforeReturnToConv);

  // D2: Page suspend followed by `resume({ themeEpochChanged: true })` must NOT call
  // `resume()` before `dispose()` + `draw()`.
  handle.suspend();
  const eventsBeforeThemeResume = diagramEvents.length;
  handle.resume({ themeEpochChanged: true });
  await settle(16);
  const eventsOnThemeResume = diagramEvents.slice(eventsBeforeThemeResume);

  // E1: Page suspend on Conversation followed by `resume({ route: { tab: "unknown" } })`
  // keeps Conversation slot active rather than stuck at `data-subtab-state="suspended"`.
  handle.suspend();
  handle.resume({ route: { tab: "unknown" } });
  await settle(8);
  const convSlot = collectByClass(host, "github-pull-subtab").find(
    (node) => node.getAttribute("data-subtab") === "conversation",
  );
  const convSlotStateAfterFallbackResume = convSlot?.getAttribute("data-subtab-state") ?? null;

  handle.dispose();
  handle.dispose();

  return {
    step: "pull-page D1 sub-tab diagram suspend, D2 single theme redraw, and E1 resume active invariant",
    eventsAfterInitial,
    eventsOnSwitchToChecks,
    eventsOnReturnToConv,
    eventsOnThemeResume,
    convSlotStateAfterFallbackResume,
    diagramsBalancedAfterDispose: diagramsBalanced(),
  };
}

async function runStackPageResumeRouteInvariantStep(stackPageMod, listMod) {
  const recordedStacks = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-stack-responses.json"), "utf8"),
  );
  const envelope = structuredClone(recordedStacks.current);
  envelope.guide = null;
  envelope.probe = null;
  envelope.comparison.left = "1".repeat(40);
  envelope.comparison.right = "2".repeat(40);
  for (const member of envelope.members) {
    member.base = "1".repeat(40);
    member.head = "2".repeat(40);
  }

  const doc = createDom();
  const winEvents = createEventTracker();
  const sandbox = createSdkSandbox({});
  loadStaticScriptInto(sandbox, "navigation.js");
  loadStaticScriptInto(sandbox, "git-path.js");
  const locationState = { pathname: "/stack/70", search: "", hash: "" };
  sandbox.location = {
    get pathname() {
      return locationState.pathname;
    },
    get search() {
      return locationState.search;
    },
    get hash() {
      return locationState.hash;
    },
    assign() {},
  };
  sandbox.history = { state: null, pushState() {}, replaceState() {} };
  sandbox.navigator = { onLine: true };
  sandbox.addEventListener = winEvents.addEventListener;
  sandbox.removeEventListener = winEvents.removeEventListener;
  sandbox.setTimeout = setTimeout;
  sandbox.clearTimeout = clearTimeout;
  sandbox.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  sandbox.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/stack?")) {
      return makeResponse(200, envelope, { etag: "stack-e1" });
    }
    if (route.startsWith("/api/plugin/github/stacks")) {
      return makeResponse(200, {
        state: "current",
        source: "https://github.com/octo/demo",
        stacks: [],
      });
    }
    return makeResponse(200, {});
  };

  /** @type {string[]} */
  const diffEvents = [];
  const mb = installRealObjectHost(doc, sandbox, listMod);
  mb.savedGitHubData = createSavedDataCoordinator();
  mb.formatInteger = (n) => String(n);
  mb.escapeHtml = (s) => String(s);
  mb.titleNodes = (t) => [String(t)];
  mb.ageLabel = (epoch) => {
    const el = doc.createElement("time");
    el.textContent = `age:${epoch}`;
    return el;
  };
  mb.retellAge = () => {};
  mb.ensureKindAssets = async () => {};
  mb.ensureAsset = async () => {};
  mb.disposePreviews = () => {};
  mb.errors = {
    withRequestDeadline: (fn, opts) => fn(opts?.owner),
    waitForSignal: () => Promise.resolve(),
  };
  mb.getRegisteredView = (kind) => {
    if (kind !== "diff") {
      return null;
    }
    return {
      async prefetch() {
        return {
          manifest: {
            files: [],
            totals: { files: 0, additions: 0, deletions: 0, exact: true },
            truncated: false,
          },
        };
      },
      async summary() {
        return { suspend() {}, resume() {}, dispose() {} };
      },
      async render(slotHost) {
        diffEvents.push("mount");
        const inner = doc.createElement("div");
        inner.textContent = "stack diff";
        slotHost.replaceChildren(inner);
        return {
          suspend() {
            diffEvents.push("suspend");
          },
          resume() {
            diffEvents.push("resume");
          },
          dispose() {
            diffEvents.push("dispose");
          },
        };
      },
    };
  };

  global.window = sandbox;
  global.document = doc;
  global.navigator = sandbox.navigator;
  global.Element = FakeElement;
  global.HTMLElement = FakeElement;
  global.Node = FakeElement;
  global.ResizeObserver = sandbox.ResizeObserver;
  global.fetch = sandbox.fetch;

  const host = doc.createElement("div");
  doc.body.append(host);
  const handle = stackPageMod.mountStackPage(
    host,
    {
      number: 70,
      tab: "",
      open() {},
    },
    mb,
  );
  await handle.ready;
  await settle(24);

  const changesSlot = collectByClass(host, "github-pull-subtab").find(
    (node) => node.getAttribute("data-subtab") === "changes",
  );
  const stateInitial = changesSlot?.getAttribute("data-subtab-state") ?? null;

  // E1: Suspend guideless stack on `changes`, then resume with `{ route: { tab: "guided" } }`
  // (which `shownTab` maps back to `"changes"`). Must activate and resume `changes`!
  handle.suspend();
  const stateWhileSuspended = changesSlot?.getAttribute("data-subtab-state") ?? null;
  const eventsBeforeGuidedResume = diffEvents.length;
  handle.resume({ route: { number: 70, tab: "guided", file: "" } });
  await settle(8);
  const stateAfterGuidedResume = changesSlot?.getAttribute("data-subtab-state") ?? null;
  const eventsOnGuidedResume = diffEvents.slice(eventsBeforeGuidedResume);

  // F1: Suspend again, evict the suspended active `changes` slot via `trim()`, then
  // resume with `{ route: { tab: "guided" } }` -> must remount `changes` cleanly instead
  // of hitting `bodyPlan -> { do: "keep" }` with an empty host.
  handle.suspend();
  const trimmed = handle.trim();
  const eventsBeforeTrimResume = diffEvents.length;
  handle.resume({ route: { number: 70, tab: "guided", file: "" } });
  await settle(24);
  const stateAfterTrimResume = changesSlot?.getAttribute("data-subtab-state") ?? null;
  const eventsOnTrimResume = diffEvents.slice(eventsBeforeTrimResume);
  const textAfterTrimResume = changesSlot?.textContent ?? "";

  handle.dispose();
  handle.dispose();

  return {
    step: "stack-page E1 guideless guided-route resume and F1 trim-then-resume remount",
    stateInitial,
    stateWhileSuspended,
    stateAfterGuidedResume,
    eventsOnGuidedResume,
    trimmed,
    stateAfterTrimResume,
    eventsOnTrimResume,
    textAfterTrimResume,
  };
}

async function runRouteColdLoadNonRetainedStep() {
  const doc = createDom();
  const sandbox = createSdkSandbox({});
  loadStaticScriptInto(sandbox, "pull-route.js");
  loadStaticScriptInto(sandbox, "issue-route.js");
  sandbox.document = doc;
  sandbox.window = sandbox;
  sandbox.location = { pathname: "/pull/7/files", search: "", hash: "" };
  global.window = sandbox;
  global.document = doc;

  const pane = doc.createElement("div");
  pane.id = "preview-pane";
  doc.body.append(pane);

  /** @param {"pull" | "issue"} which */
  async function checkColdMount(which) {
    pane.replaceChildren();
    const placeholder = doc.createElement("div");
    placeholder.className = "pull-request-placeholder mb-delayed-loading";
    placeholder.setAttribute("data-preview-empty", "");
    pane.append(placeholder);

    let stageCalls = 0;
    let adoptCalls = 0;
    let renderNodeCalls = 0;
    let endNavCalls = 0;
    const fakeStore = {
      stage() {
        stageCalls += 1;
        return { host: doc.createElement("div"), committed: false, cancelled: false };
      },
      adopt(pending) {
        adoptCalls += 1;
        return pending;
      },
      commit() {
        return null;
      },
      cancelStage() {},
    };
    const api = which === "pull" ? sandbox.MetabrowserPullRoute : sandbox.MetabrowserIssueRoute;
    const kind = which === "pull" ? "pull-request" : "issue";
    const mountView = api.createViewMount({
      sdk: {
        ensureKindAssets: async () => {},
        getRegisteredView: () => ({
          async render(host) {
            const inner = doc.createElement("div");
            inner.textContent = `rendered-${which}`;
            host.append(inner);
            return { ready: Promise.resolve(), dispose() {} };
          },
        }),
      },
      isCurrent: () => true,
      renderHtml() {},
      renderNode(node) {
        renderNodeCalls += 1;
        const wrap = doc.createElement("div");
        wrap.className = "preview-surface-host";
        wrap.dataset.surfaceState = "active";
        wrap.append(node);
        pane.replaceChildren(wrap);
      },
      beginNavigation: () => false,
      endNavigation() {
        endNavCalls += 1;
      },
      stageNode: () => null,
      showLoadFailure() {},
      getSurfaceStore: () => fakeStore,
    });
    const handle = await mountView(1, kind, { number: 7, tab: "files" });
    const placeholderGoneBeforeReady = pane.querySelector(".pull-request-placeholder") === null;
    await handle.ready;
    return {
      stageCalls,
      renderNodeCalls,
      adoptCalls,
      endNavCalls,
      placeholderGoneBeforeReady,
      surfaceKeyAfterReady: pane.firstElementChild?.dataset?.surfaceKey ?? null,
    };
  }

  return {
    step: "pull-route and issue-route cold load with loaded store replaces empty placeholder immediately",
    pull: await checkColdMount("pull"),
    issue: await checkColdMount("issue"),
  };
}

async function main() {
  const listMod = await import(pathToFileURL(path.join(staticDir, "object-list.js")).href);
  const chromeMod = await import(pathToFileURL(path.join(githubDir, "github-list-chrome.js")).href);
  const pullsPageMod = await import(pathToFileURL(path.join(githubDir, "pulls-page.js")).href);
  const issuesPageMod = await import(pathToFileURL(path.join(githubDir, "issues-page.js")).href);
  const issuesPanelMod = await import(pathToFileURL(path.join(githubDir, "issues-panel.js")).href);
  const issuePageMod = await import(pathToFileURL(path.join(githubDir, "issue-page.js")).href);

  // Prime route codecs before importing pull-page.js / stack-page.js.
  const codecSandbox = createSdkSandbox({});
  loadStaticScriptInto(codecSandbox, "navigation.js");
  loadStaticScriptInto(codecSandbox, "git-path.js");
  global.window = codecSandbox;
  const pullPageMod = await withOperationalRequests(
    await import(pathToFileURL(path.join(githubDir, "pull-page.js")).href),
  );
  const stackPageMod = await withOperationalRequests(
    await import(pathToFileURL(path.join(githubDir, "stack-page.js")).href),
  );

  if (process.argv.includes("--discussion-budgets")) {
    const result = await runDiscussionBudgetStep(issuePageMod, pullPageMod, listMod);
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    return;
  }
  const steps = [
    await runToolbarStep(chromeMod),
    await runPullsPageStep(pullsPageMod, listMod),
    await runIssuesPageStep(issuesPageMod, listMod),
    await runIssuesPagePendingPanelHandoffStep(issuesPageMod, issuesPanelMod, listMod),
    await runIssuePageStep(issuePageMod, listMod),
    await runPullPageDiagramAndThemeStep(pullPageMod, listMod),
    await runStackPageResumeRouteInvariantStep(stackPageMod, listMod),
    await runRouteColdLoadNonRetainedStep(),
  ];

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
