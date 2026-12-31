// Focused browserless invariant checks for folder sibling T2 warmup:
// 1. Exact T2 cache-key alignment across folder sibling views (`Treemap`, `Pulse`,
//    `Activity`, `Contributors`) routed through `mb.warmup.registerWarmup("T2", ...)`.
// 2. Zero post-click duplicate requests when mounting `Pulse`, `Activity`, `Contributors`,
//    and `Treemap` after Overview T2 warmup settles.
// 3. Non-blocking stylesheet pre-attachment (`media="print"` -> `"all"` on load) so
//    `ensurePulseStyles` / `ensureActivityStyles` / `ensureContributorsStyles` resolve
//    synchronously with 0 new `<link>` elements on tab click.
// 4. `Treemap` full rollup LRU cache invalidation on `mb.onInventoryChange`.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const folderUrl = (name) =>
  pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/folder", name)).href;

function makeResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    async json() {
      return body;
    },
    async text() {
      return JSON.stringify(body);
    },
  };
}

function createFakeDom(rootKind = "git") {
  const createEl = (tag) => {
    const attrs = new Map();
    const listeners = new Map();
    const classes = new Set();
    const styleProps = new Map();
    const el = {
      nodeType: 1,
      tagName: String(tag).toUpperCase(),
      ownerDocument: null,
      parentNode: null,
      parentElement: null,
      childNodes: [],
      children: [],
      hidden: false,
      isConnected: true,
      dataset: {},
      rel: "",
      href: "",
      media: "",
      sheet: null,
      type: "",
      value: "",
      placeholder: "",
      scrollTop: 0,
      clientWidth: 800,
      clientHeight: 500,
      clientLeft: 0,
      clientTop: 0,
      _innerHTML: "",
      _textContent: "",
      get className() {
        return [...classes].join(" ");
      },
      set className(val) {
        classes.clear();
        for (const c of String(val).split(/\s+/).filter(Boolean)) {
          classes.add(c);
        }
      },
      classList: {
        add(...names) {
          for (const n of names) {
            if (n) {
              classes.add(n);
            }
          }
        },
        remove(...names) {
          for (const n of names) {
            classes.delete(n);
          }
        },
        toggle(n, force) {
          if (force ?? !classes.has(n)) {
            classes.add(n);
          } else {
            classes.delete(n);
          }
        },
        contains: (n) => classes.has(n),
      },
      style: {
        height: "",
        width: "",
        cursor: "",
        setProperty: (k, v) => styleProps.set(k, String(v)),
        removeProperty: (k) => styleProps.delete(k),
      },
      setAttribute(name, value) {
        attrs.set(name, String(value));
        if (name.startsWith("data-")) {
          const prop = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
          this.dataset[prop] = String(value);
        }
      },
      getAttribute(name) {
        return attrs.has(name) ? attrs.get(name) : null;
      },
      removeAttribute(name) {
        attrs.delete(name);
      },
      addEventListener(type, fn) {
        const list = listeners.get(type) ?? [];
        list.push(fn);
        listeners.set(type, list);
      },
      removeEventListener(type, fn) {
        const list = listeners.get(type);
        if (!list) {
          return;
        }
        listeners.set(
          type,
          list.filter((f) => f !== fn),
        );
      },
      _emit(type, evt = {}) {
        for (const fn of [...(listeners.get(type) ?? [])]) {
          fn(evt);
        }
      },
      append(...nodes) {
        for (const raw of nodes) {
          if (raw === null || raw === undefined) {
            continue;
          }
          const node = typeof raw === "string" ? doc.createTextNode(raw) : raw;
          node.parentNode = this;
          node.parentElement = this;
          this.childNodes.push(node);
          if (node.nodeType === 1) {
            this.children.push(node);
          }
        }
      },
      appendChild(node) {
        this.append(node);
        return node;
      },
      insertBefore(node, ref) {
        const idx = this.children.indexOf(ref);
        node.parentNode = this;
        node.parentElement = this;
        if (idx === -1) {
          this.childNodes.push(node);
          if (node.nodeType === 1) {
            this.children.push(node);
          }
        } else {
          this.childNodes.splice(idx, 0, node);
          if (node.nodeType === 1) {
            this.children.splice(idx, 0, node);
          }
        }
        return node;
      },
      replaceChildren(...nodes) {
        this.childNodes = [];
        this.children = [];
        this.append(...nodes);
      },
      remove() {
        if (this.parentNode) {
          this.parentNode.childNodes = this.parentNode.childNodes.filter((n) => n !== this);
          this.parentNode.children = this.parentNode.children.filter((n) => n !== this);
          this.parentNode = null;
          this.parentElement = null;
        }
      },
      contains(other) {
        if (other === this) {
          return true;
        }
        return this.children.some((c) => c.contains?.(other));
      },
      closest() {
        return null;
      },
      querySelector(sel) {
        const all = this.querySelectorAll(sel);
        return all[0] ?? null;
      },
      querySelectorAll(sel) {
        const out = [];
        const walk = (n) => {
          for (const child of n.children ?? []) {
            if (matchesSimple(child, sel)) {
              out.push(child);
            }
            walk(child);
          }
        };
        walk(this);
        return out;
      },
      getBoundingClientRect() {
        return { top: 80, left: 0, width: this.clientWidth, height: this.clientHeight };
      },
      get firstElementChild() {
        return this.children[0] ?? null;
      },
      get lastElementChild() {
        return this.children[this.children.length - 1] ?? null;
      },
      set innerHTML(v) {
        this._innerHTML = String(v);
        this.childNodes = [];
        this.children = [];
        // Parse basic class-bearing divs for treemap view queries.
        const tagRe = /<(div|ul|h2|button|span)\b([^>]*)>/gi;
        for (const m of this._innerHTML.matchAll(tagRe)) {
          const child = createEl(m[1]);
          const cls = /class="([^"]*)"/.exec(m[2]);
          if (cls) {
            child.className = cls[1];
          }
          this.append(child);
        }
      },
      get innerHTML() {
        return this._innerHTML;
      },
      set textContent(v) {
        this._textContent = String(v);
        this.childNodes = [];
        this.children = [];
      },
      get textContent() {
        return this._textContent;
      },
    };
    el.ownerDocument = doc;
    return el;
  };

  function matchesSimple(el, sel) {
    const linkMatch = /^link\[rel="([^"]+)"\]\[href="([^"]+)"\]$/.exec(sel);
    if (linkMatch) {
      return el.tagName === "LINK" && el.rel === linkMatch[1] && el.href === linkMatch[2];
    }
    if (sel.startsWith(".")) {
      return el.classList.contains(sel.slice(1));
    }
    return el.tagName === sel.toUpperCase();
  }

  const rootKindEl = {
    getAttribute(name) {
      return name === "data-root-kind" ? rootKind : null;
    },
  };
  const doc = {
    createElement: createEl,
    createTextNode(text) {
      return { nodeType: 3, textContent: String(text), ownerDocument: doc };
    },
    head: null,
    documentElement: null,
    getElementById(id) {
      return id === "header-root-kind" ? rootKindEl : null;
    },
    querySelector(sel) {
      return doc.head?.querySelector(sel) ?? null;
    },
  };
  doc.head = createEl("head");
  doc.documentElement = createEl("html");
  // Simulate browser stylesheet async load on <link rel="stylesheet"> appended to head.
  const origAppend = doc.head.append.bind(doc.head);
  doc.head.append = (...nodes) => {
    origAppend(...nodes);
    for (const n of nodes) {
      if (n.tagName === "LINK" && n.rel === "stylesheet") {
        n._mediaAtAppend = n.media;
        queueMicrotask(() => {
          n.sheet = { cssRules: [] };
          n._emit("load");
        });
      }
    }
  };
  return doc;
}

async function waitFor(predicate, label, timeoutMs = 2000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (predicate()) {
      return;
    }
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error(`Timed out waiting for: ${label}`);
}

async function main() {
  const doc = createFakeDom("git");
  const sandbox = createSdkSandbox({ document: doc });
  const storeApi = sandbox.MetabrowserObjectStore;
  const repoPulseMod = await import(folderUrl("repo-pulse-panel.js"));
  const pulseViewMod = await import(folderUrl("pulse-view.js"));
  const activityViewMod = await import(folderUrl("activity-view.js"));
  const contributorsViewMod = await import(folderUrl("contributors-view.js"));
  const treemapMapMod = await import(folderUrl("treemap-map.js"));
  const treemapCompactMod = await import(folderUrl("treemap-compact.js"));
  const treemapMod = await import(folderUrl("treemap.js"));

  globalThis.document = doc;
  globalThis.window = globalThis;
  globalThis.HTMLElement = class HTMLElement {};
  globalThis.addEventListener = () => {};
  globalThis.removeEventListener = () => {};
  globalThis.innerHeight = 900;
  globalThis.devicePixelRatio = 1;
  globalThis.location = { pathname: "/view/", hash: "", origin: "http://127.0.0.1:8411" };
  globalThis.METABROWSER_REPOSITORY_CONTEXT = {
    owner: "octo",
    name: "demo",
    host: "github.com",
    served_prefix: "",
    revision: "rev-p3b",
  };
  // Track P3A contract: warm `/api/source/refs` cached by `source-ref-selector.js` using its
  // real composite `\0`-delimited `currentRefsRevision()` (`"${pin}\0${rev}\0${branch}"`).
  globalThis.MetabrowserSourceRefSelector = {
    readCachedRefs(kind) {
      if (kind === "branch") {
        return {
          revision: "pin-p3b\0rev-p3b\0main",
          refs: [
            {
              name: "main",
              ref: "refs/heads/main",
              oid: "a".repeat(40),
              current: true,
              is_default: true,
              updated_at: "2026-12-20T15:00:00Z",
            },
          ],
        };
      }
      if (kind === "tag") {
        return {
          revision: "pin-p3b\0rev-p3b\0main",
          refs: [
            {
              name: "v1.0.0",
              ref: "refs/tags/v1.0.0",
              oid: "b".repeat(40),
              updated_at: "2026-12-19T12:00:00Z",
            },
          ],
        };
      }
      return null;
    },
  };

  // ── 1. Non-blocking stylesheet pre-attachment during T2 idle ──────────
  const sheetDoc = createFakeDom("git");
  await repoPulseMod.preloadRootTabAssets(sheetDoc);
  const attachedLinks = sheetDoc.head.children.filter(
    (el) => el.tagName === "LINK" && el.rel === "stylesheet",
  );
  assert.deepEqual(
    attachedLinks.map((el) => String(el.href).split("/").pop()),
    ["pulse-tab.css", "activity.css", "contributors.css"],
    "preloadRootTabAssets must attach all 3 tab stylesheets",
  );
  for (const link of attachedLinks) {
    assert.equal(
      link._mediaAtAppend,
      "print",
      "stylesheets must attach non-blockingly with media='print' during T2 idle",
    );
    assert.equal(link.media, "all", "stylesheets must flip to media='all' once loaded");
  }
  // Clicking tabs later must resolve ensure*Styles synchronously with 0 additional <link> tags.
  await pulseViewMod.ensurePulseStyles(sheetDoc);
  await activityViewMod.ensureActivityStyles(sheetDoc);
  await contributorsViewMod.ensureContributorsStyles(sheetDoc);
  assert.equal(
    sheetDoc.head.children.length,
    3,
    "ensure*Styles must reuse T2-attached stylesheets with 0 duplicate <link> elements",
  );

  // Interactive ensure*Styles() eagerly promotes an in-flight T2 `<link media="print">` to `"all"`.
  const deferredDoc = createFakeDom("git");
  const deferredLinks = [];
  const rawDeferredAppend = deferredDoc.head.append;
  deferredDoc.head.append = (...nodes) => {
    for (const n of nodes) {
      n.parentNode = deferredDoc.head;
      n.parentElement = deferredDoc.head;
      deferredDoc.head.childNodes.push(n);
      if (n.nodeType === 1) {
        deferredDoc.head.children.push(n);
      }
      if (n.tagName === "LINK" && n.rel === "stylesheet") {
        n._mediaAtAppend = n.media;
        deferredLinks.push(n);
      }
    }
  };
  void rawDeferredAppend;
  const t2PulseSheet = pulseViewMod.ensurePulseStyles(deferredDoc, { nonBlocking: true });
  const t2ActivitySheet = activityViewMod.ensureActivityStyles(deferredDoc, { nonBlocking: true });
  const t2ContribSheet = contributorsViewMod.ensureContributorsStyles(deferredDoc, {
    nonBlocking: true,
  });
  assert.equal(deferredLinks.length, 3);
  for (const link of deferredLinks) {
    assert.equal(link.media, "print", "in-flight T2 link must start as media='print'");
  }
  // Interactive click promotes all three synchronously before `load` fires.
  const interactivePulseSheet = pulseViewMod.ensurePulseStyles(deferredDoc);
  const interactiveActivitySheet = activityViewMod.ensureActivityStyles(deferredDoc);
  const interactiveContribSheet = contributorsViewMod.ensureContributorsStyles(deferredDoc);
  for (const link of deferredLinks) {
    assert.equal(
      link.media,
      "all",
      "interactive ensure*Styles must eagerly promote media='print' -> 'all' while loading",
    );
    link.sheet = { cssRules: [] };
    link._emit("load");
  }
  await Promise.all([
    t2PulseSheet,
    t2ActivitySheet,
    t2ContribSheet,
    interactivePulseSheet,
    interactiveActivitySheet,
    interactiveContribSheet,
  ]);

  // Failed stylesheet load during preloadRootTabAssets must NOT latch preloadedTabStylesByDoc.
  const retryDoc = createFakeDom("git");
  let failNextSheet = true;
  const retryOrigAppend = retryDoc.head.append.bind(retryDoc.head);
  retryDoc.head.append = (...nodes) => {
    if (failNextSheet && nodes.some((n) => n.tagName === "LINK" && n.rel === "stylesheet")) {
      failNextSheet = false;
      for (const n of nodes) {
        n.parentNode = retryDoc.head;
        n.parentElement = retryDoc.head;
        retryDoc.head.childNodes.push(n);
        if (n.nodeType === 1) {
          retryDoc.head.children.push(n);
        }
        if (n.tagName === "LINK" && n.rel === "stylesheet") {
          queueMicrotask(() => n._emit("error"));
        }
      }
      return;
    }
    retryOrigAppend(...nodes);
  };
  await repoPulseMod.preloadRootTabAssets(retryDoc);
  assert.equal(
    retryDoc.head.children.filter((el) => el.rel === "stylesheet").length,
    2,
    "failed stylesheet must be removed so retry can re-attach it",
  );
  await repoPulseMod.preloadRootTabAssets(retryDoc);
  assert.equal(
    retryDoc.head.children.filter((el) => el.rel === "stylesheet").length,
    3,
    "preloadRootTabAssets retry must re-attach previously failed stylesheet",
  );

  // ── 2. Exact T2 cache-key alignment across Pulse, Activity, Contributors & Treemap ──
  const reqs = [];
  let inFlight = 0;
  let maxConcurrentDuringT2 = 0;
  let trackingT2Concurrency = false;
  const oid1 = "1".repeat(40);
  const sampleTree = {
    path: "",
    index_status: "done",
    indexed_files: 2,
    max_files: 500000,
    truncated: false,
    node: {
      type: "dir",
      name: "demo",
      path: "",
      state: "complete",
      total_files: 2,
      unignored_files: 1,
      total_size: 300,
      unignored_size: 100,
      dominant_ext: ".js",
      children: [
        { type: "file", name: "index.js", path: "index.js", size: 100, ext: ".js", mtime: 1 },
        {
          type: "file",
          name: "ignored.log",
          path: "ignored.log",
          size: 200,
          ext: ".log",
          gitignored: true,
          mtime: 1,
        },
      ],
    },
  };

  const mockFetch = async (url, init = {}) => {
    inFlight += 1;
    if (trackingT2Concurrency && inFlight > maxConcurrentDuringT2) {
      maxConcurrentDuringT2 = inFlight;
    }
    try {
      const u = String(url);
      const method = init.method ?? "GET";
      reqs.push({ method, url: u });
      if (u.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          available: true,
          window: u.includes("window=30d") ? "30d" : "all",
          scope: "default",
          commits: [
            {
              oid: oid1,
              title: "Initial commit",
              authored_at: "2026-12-20T15:00:00Z",
              additions: 10,
              deletions: 2,
              is_merge: false,
              actor: { name: "Octo", login: "octocat" },
            },
          ],
        });
      }
      if (u.startsWith("/api/git/pulse")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "g-p3b",
          window: u.includes("window=30d") ? "30d" : "all",
          scope: "default",
          default_branch: "main",
          served_ref: "main",
          progress: { state: "ready", commits_scanned: 5, truncated: false, reason: null },
          totals: {
            commits_default: 5,
            commits_all: 5,
            commits_window: 5,
            branches: 2,
            tags: 1,
            contributors_total: 1,
          },
          cadence: { unit: "day", buckets: [] },
          top_contributors: [
            {
              id: "git:aaaa1111",
              commits: 5,
              share: 1,
              sample_commit_oid: oid1,
              actor: { name: "Octo" },
            },
          ],
          active_branches: [
            { name: "main", oid: oid1, is_default: true, updated_at: "2026-12-20T15:00:00Z" },
            { name: "feat/x", oid: oid1, is_default: false, updated_at: "2026-12-19T15:00:00Z" },
          ],
        });
      }
      if (u.startsWith("/api/git/contributors")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "gc-p3b",
          window: "all",
          scope: "default",
          progress: { state: "ready", commits_scanned: 5, truncated: false, reason: null },
          totals: {
            contributors_total: 1,
            contributors_matching: 1,
            contributors_active_30d: 1,
          },
          rows: [
            {
              id: "git:aaaa1111",
              actor: { name: "Octo" },
              commits: 5,
              coauthored_commits: 0,
              share: 1,
              sample_commit_oid: oid1,
              first_commit_at: "2026-12-01T00:00:00Z",
              last_commit_at: "2026-12-20T15:00:00Z",
              buckets: [],
            },
          ],
          next_after: null,
        });
      }
      if (u.startsWith("/api/git/contributor?")) {
        return makeResponse(200, {
          is_repo: true,
          id: "git:aaaa1111",
          scope: "default",
          commits_default: 5,
          commits_all: 5,
          top_areas: [],
          recent_commits: [],
          identities: null,
        });
      }
      if (u.startsWith("/api/updates")) {
        return makeResponse(200, {
          is_repo: true,
          window: u.includes("window=all") ? "all" : "30d",
          scope: "default",
          generation: "u-p3b",
          anchored_now: 1766242800,
          sources: [
            { id: "git", state: "ready", covers_since: null, reason: null },
            { id: "github-activity", state: "ready", covers_since: null, reason: null },
          ],
          rows: [],
          counts_by_kind: {},
          raw_counts_by_kind: {},
          next_after: null,
        });
      }
      if (u.startsWith("/api/plugin/github/repo-metadata")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          revision: "meta-p3b",
          refreshing: false,
          hold: null,
          last_refresh: { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
          repository: {
            type: "repository",
            id: "root",
            href: "/view/",
            title: "octo/demo",
            updated_at: "2026-12-20T15:00:00Z",
            standing: { releases_total: 2, default_branch: "main" },
          },
          releases: [],
          releases_total: 2,
        });
      }
      if (u.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          last_refresh: null,
          attributions_by_git_id: { "git:aaaa1111": "octocat" },
          attributions_by_oid: { [oid1]: "octocat" },
          profiles: {
            octocat: {
              login: "octocat",
              name: "The Octocat",
              avatar_url: null,
              html_url: "https://github.com/octocat",
            },
          },
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      if (u.startsWith("/api/plugin/github/activity")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          refreshing: false,
          revision: "act-p3b",
          last_refresh: { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
          releases: [],
          pulls: { opened: 1, merged: 1, closed: 0, open_total: 1, limited: false },
          issues: { opened: 0, closed: 0, open_total: 0, limited: false },
          branches: [],
        });
      }
      if (u.startsWith("/api/plugin/github/releases")) {
        return makeResponse(200, {
          state: "current",
          reason: null,
          freshness: "current",
          backing: "releases",
          refreshing: false,
          revision: "rel-p3b",
          generation: "rel-gen",
          last_refresh: { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
          rows: [],
          complete: true,
          total_count: 2,
        });
      }
      throw new Error(`Unexpected fetch ${method} ${u}`);
    } finally {
      inFlight -= 1;
    }
  };

  let prefetchListCalls = 0;
  const store = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-p3b", repository: "github.com/octo/demo" }),
    prefetchListModule: () => {
      prefetchListCalls += 1;
    },
  });
  storeApi.registerPulseProjections(store, {
    fetch: mockFetch,
    gitPollIntervalMs: 5,
    metadataPollIntervalMs: 5,
  });

  const counterpartsPrefetched = [];
  const rollupFetches = [];
  const inventoryListeners = new Set();
  const t2Registrations = [];
  const mb = Object.assign(Object.create(sandbox.metabrowser), {
    objects: store,
    prefs: {
      get(key) {
        if (key === "folder.rollup") {
          return { metric: "files", includeIgnored: false };
        }
        return null;
      },
      set() {},
    },
    fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    fileTypes: {
      distributionKeyForExtension: (ext) => ext,
    },
    directoryTotals: { subscribe: () => () => {} },
    formatFileCount: (n) => `${n} files`,
    formatSize: (n) => `${n} B`,
    countClass: () => "",
    sizeHtml: (n) => `${n} B`,
    fileTypeIcon: () => ({ svg: "", className: "", style: "" }),
    sourceKind: () => "filesystem",
    navigation: {
      open: () => Promise.resolve(),
      current: () => ({ path: "", fragment: "" }),
    },
    viewState: {
      isActive: () => true,
      subscribeActive: () => () => {},
    },
    tooltip: { show() {}, hide() {} },
    mountInfiniteScrollSentinel: () => ({ sync() {}, dispose() {} }),
    filterControls: {
      groupHtml: () => "",
      menuGroupHtml: () => "",
      checkHtml: () => "",
      toggleHtml: () => "",
      bind: () => () => {},
      keepFocus: () => () => {},
    },
    prefetchCounterpart(page, opts) {
      counterpartsPrefetched.push({ page, view: opts?.view ?? "" });
      return Promise.resolve();
    },
    fetchRollup(scopePath, opts) {
      rollupFetches.push({ path: scopePath, opts });
      return Promise.resolve(sampleTree);
    },
    watchRollup(scopePath, opts, onUpdate) {
      rollupFetches.push({ path: scopePath, opts, viaWatch: true });
      onUpdate(sampleTree);
      return { refresh: () => Promise.resolve(), stale: () => false, dispose() {} };
    },
    onInventoryChange(fn) {
      inventoryListeners.add(fn);
      return () => inventoryListeners.delete(fn);
    },
    warmup: {
      registerWarmup(tier, id, fn, opts) {
        let active = true;
        const entry = {
          tier,
          id,
          opts,
          run: () => {
            if (active) {
              return fn({ signal: new AbortController().signal, generation: 1 });
            }
            return undefined;
          },
        };
        t2Registrations.push(entry);
        return () => {
          active = false;
        };
      },
    },
  });

  const overviewHost = doc.createElement("div");
  globalThis.window.metabrowser = mb;
  const overviewHandle = repoPulseMod.mountRepoPulsePanel(
    overviewHost,
    { path: "" },
    { root: true, isGithub: true },
    mb,
    {},
  );
  await waitFor(
    () => inFlight === 0 && t2Registrations.length > 0,
    "overview initial settle + T2 warmup registration",
  );

  // Assert routed through mb.warmup.registerWarmup("T2", ...)
  assert.equal(t2Registrations[0].tier, "T2");
  assert.equal(t2Registrations[0].id, "folder:root-tabs");

  // Run T2 warmup task and verify single-slot async execution (max concurrency === 1).
  trackingT2Concurrency = true;
  for (const reg of t2Registrations.splice(0)) {
    const runPromise = reg.run();
    assert.ok(
      runPromise && typeof runPromise.then === "function",
      "folder:root-tabs T2 callback must return a Promise holding the concurrency=1 slot",
    );
    await runPromise;
  }
  trackingT2Concurrency = false;
  assert.equal(
    maxConcurrentDuringT2,
    1,
    `folder:root-tabs T2 must run sequentially with max 1 concurrent request; saw ${maxConcurrentDuringT2}`,
  );
  await waitFor(
    () =>
      inFlight === 0 &&
      doc.head.children.filter((el) => el.rel === "stylesheet").length === 3 &&
      reqs.some((r) => r.url.startsWith("/api/git/contributor?")) &&
      reqs.some(
        (r) =>
          r.url.startsWith("/api/plugin/github/contributors?") && r.url.includes("login=octocat"),
      ) &&
      reqs.some(
        (r) =>
          r.url.startsWith("/api/plugin/github/activity?") &&
          r.url.includes("window=30d") &&
          r.url.includes("branch=main") &&
          r.url.includes("branch=feat%2Fx"),
      ),
    "T2 warmup exact keys settled",
  );

  // Verify exact warmed keys:
  assert.ok(prefetchListCalls >= 1, "T2 must call mb.objects.prefetchList()");
  assert.deepEqual(
    counterpartsPrefetched,
    [
      { page: "/view/", view: "pulse" },
      { page: "/view/", view: "activity" },
      { page: "/view/", view: "contributors" },
    ],
    "T2 must prefetch sibling counterparts for pulse, activity, contributors",
  );
  assert.equal(rollupFetches.length, 1, "T2 must warm Treemap full rollup once");
  assert.deepEqual(
    {
      ext_rank: rollupFetches[0].opts.ext_rank,
      depth: rollupFetches[0].opts.depth,
      top: rollupFetches[0].opts.top,
      nodes: rollupFetches[0].opts.nodes,
      encoding: rollupFetches[0].opts.encoding,
      ignored: rollupFetches[0].opts.ignored,
    },
    treemapMapMod.treemapFullRollupQuery(false),
    "T2 must warm exact treemapFullRollupQuery(false) matching folder.rollup pref",
  );
  assert.ok(
    reqs.some((r) => r.url.startsWith("/api/git/pulse/commits?") && r.url.includes("window=30d")),
    "T2 must warm git-pulse-commits for window=30d",
  );
  assert.ok(
    reqs.some((r) => r.url.startsWith("/api/updates?") && r.url.includes("window=all")),
    "T2 must warm updates for window=all",
  );
  assert.ok(
    reqs.some(
      (r) => r.url.startsWith("/api/plugin/github/activity?") && r.url.includes("window=all"),
    ),
    "T2 must warm github-activity for window=all",
  );
  assert.ok(
    reqs.some((r) => r.url.startsWith("/api/plugin/github/releases")),
    "T2 must warm github-releases unconditionally even when releasesTotal <= 10",
  );

  // Snapshot request counts before clicking all 4 sibling views!
  const reqsBeforeClicks = reqs.length;
  const rollupsBeforeClick = rollupFetches.length;

  // Click Pulse tab -> 0 post-click network requests (refs served from SourceRefSelector cache)!
  const pulseHost = doc.createElement("div");
  const pulseHandle = await pulseViewMod.renderPulseView(pulseHost, { path: "" }, mb, {
    isGithub: true,
    fetch: mockFetch,
  });
  await pulseHandle.ready;
  assert.equal(
    reqs.length,
    reqsBeforeClicks,
    `Pulse tab click must issue 0 duplicate requests; got ${JSON.stringify(reqs.slice(reqsBeforeClicks))}`,
  );
  pulseHandle.dispose();

  // Click Activity tab -> 0 post-click network requests!
  const activityHost = doc.createElement("div");
  const activityHandle = await activityViewMod.renderActivityView(activityHost, { path: "" }, mb, {
    isGithub: true,
    fetch: mockFetch,
  });
  await activityHandle.ready;
  assert.equal(
    reqs.length,
    reqsBeforeClicks,
    `Activity tab click must issue 0 duplicate requests; got ${JSON.stringify(reqs.slice(reqsBeforeClicks))}`,
  );
  activityHandle.dispose();

  // Click Contributors tab -> 0 post-click network requests (row #1 detail already warm)!
  const contribHost = doc.createElement("div");
  const contribHandle = await contributorsViewMod.renderContributorsView(
    contribHost,
    { path: "" },
    mb,
    { isGithub: true },
  );
  await contribHandle.ready;
  assert.equal(
    reqs.length,
    reqsBeforeClicks,
    `Contributors tab click must issue 0 duplicate requests; got ${JSON.stringify(reqs.slice(reqsBeforeClicks))}`,
  );
  contribHandle.dispose();

  // Click Treemap tab -> 0 post-click /api/rollup requests!
  let treemapRenderer = null;
  const treemapMb = Object.assign(Object.create(mb), {
    registerView(_kind, viewId, spec) {
      if (viewId === "treemap") {
        treemapRenderer = spec.render;
      }
    },
  });
  // Share the exact same warm rollup cache key (`mb`) by registering against `mb` directly.
  mb.registerView = (_kind, viewId, spec) => {
    if (viewId === "treemap") {
      treemapRenderer = spec.render;
    }
  };
  const palette = { classFor: () => "", styleFor: () => "", paint() {} };
  const rollupControls = {
    mount: () => () => {},
    get: () => ({ metric: "files", includeIgnored: false }),
    subscribe: () => () => {},
  };
  treemapMod.registerTreemap(mb, palette, rollupControls);
  assert.ok(treemapRenderer, "treemap view must register");
  const treemapHost = doc.createElement("div");
  const treemapHandle = treemapRenderer(treemapHost, { path: "", raw: {} });
  assert.equal(
    rollupFetches.length,
    rollupsBeforeClick,
    "Treemap tab click must consume warm T2 full rollup with 0 /api/rollup fetches",
  );
  // Inventory invalidation evicts cache and promotes to live refresh when refreshed.
  for (const listener of [...inventoryListeners]) {
    listener(["index.js"]);
  }
  assert.equal(
    treemapMapMod.peekWarmTreemapRollup(mb, "", false),
    null,
    "inventory change must evict warm treemap rollup cache",
  );
  await treemapHandle.refresh({ path: "", raw: {} });
  assert.equal(
    rollupFetches.length,
    rollupsBeforeClick + 1,
    "explicit refresh after invalidation must fetch fresh full rollup",
  );
  treemapHandle.dispose();
  void treemapMb;

  // ── 3. treemap-compact.js schedules T2 full rollup warmup once compact snapshot settles
  //       and re-schedules on resume() when suspended before T2 ran ──
  const compactT2 = [];
  const compactFetches = [];
  let compactApply = null;
  const compactMb = Object.assign(Object.create(mb), {
    fetchRollup(scopePath, opts) {
      compactFetches.push({ path: scopePath, opts });
      return Promise.resolve(sampleTree);
    },
    watchRollup(_scopePath, _opts, onUpdate) {
      compactApply = onUpdate;
      return { refresh: () => Promise.resolve(), stale: () => false, dispose() {} };
    },
    warmup: {
      registerWarmup(tier, id, fn, opts) {
        let cancelled = false;
        const entry = {
          tier,
          id,
          fn,
          opts,
          get cancelled() {
            return cancelled;
          },
        };
        compactT2.push(entry);
        return () => {
          cancelled = true;
        };
      },
    },
  });
  const compactHost = doc.createElement("div");
  const compactHandle = treemapCompactMod.mountCompactTreemap(
    compactHost,
    { path: "sub" },
    compactMb,
    palette,
    rollupControls,
    {},
  );
  compactHandle.follow(sampleTree);
  assert.ok(compactApply, "compact treemap must start watch once breakdown settles");
  compactApply(sampleTree);
  assert.equal(compactT2.length, 1, "compact treemap must register T2 full rollup warmup");
  assert.equal(compactT2[0].tier, "T2");
  assert.equal(compactT2[0].id, "treemap:full-rollup:sub");
  // Suspend cancels pending warmup; resume re-schedules it because rollup is not yet warm!
  compactHandle.suspend();
  assert.equal(compactT2[0].cancelled, true, "suspend must cancel pending T2 warmup");
  compactHandle.resume();
  assert.equal(
    compactT2.length,
    2,
    "resume must re-schedule T2 warmup when cancelled in suspend and not yet warm",
  );
  await compactT2[1].fn({ signal: new AbortController().signal, generation: 2 });
  assert.equal(compactFetches.length, 1);
  assert.equal(compactFetches[0].opts.nodes, "max");
  assert.equal(compactFetches[0].opts.ignored, "exclude");
  // Subsequent suspend/resume when already warm must NOT re-schedule.
  compactHandle.suspend();
  compactHandle.resume();
  assert.equal(compactT2.length, 2, "resume must not re-schedule when rollup is already warm");
  compactHandle.dispose();

  // ── 4. Treemap ref-counted AbortController survival on T2 abort + path-scoped invalidation ──
  let resolveJoinedRollup = null;
  let joinedUnderlyingAborted = false;
  let soleUnderlyingAborted = false;
  let resolveUnrelatedRollup = null;
  let refCountRollupFetches = 0;
  const rcMb = Object.assign(Object.create(mb), {
    fetchRollup(scopePath, opts) {
      refCountRollupFetches += 1;
      if (scopePath === "dir-join") {
        return new Promise((resolve, reject) => {
          opts?.signal?.addEventListener("abort", () => {
            joinedUnderlyingAborted = true;
            const err = new Error("aborted");
            err.name = "AbortError";
            reject(err);
          });
          resolveJoinedRollup = () => resolve({ ...sampleTree, path: "dir-join" });
        });
      }
      if (scopePath === "dir-sole") {
        return new Promise((_resolve, reject) => {
          opts?.signal?.addEventListener("abort", () => {
            soleUnderlyingAborted = true;
            const err = new Error("aborted");
            err.name = "AbortError";
            reject(err);
          });
        });
      }
      if (scopePath === "dir-keep") {
        return new Promise((resolve) => {
          resolveUnrelatedRollup = () => resolve({ ...sampleTree, path: "dir-keep" });
        });
      }
      return Promise.resolve(sampleTree);
    },
  });
  const t2JoinCtrl = new AbortController();
  const t2JoinPromise = treemapMapMod.warmTreemapRollup(rcMb, "dir-join", false, {
    signal: t2JoinCtrl.signal,
  });
  const t4JoinPromise = treemapMapMod.joinWarmTreemapRollup(rcMb, "dir-join", false);
  assert.ok(t4JoinPromise, "T4 must join active in-flight T2 rollup");
  assert.equal(refCountRollupFetches, 1, "single-flight must issue exactly 1 rollup fetch");
  // Aborting T2 while T4 is attached must NOT abort the underlying fetch!
  t2JoinCtrl.abort();
  assert.equal(
    joinedUnderlyingAborted,
    false,
    "aborting T2 signal must not abort shared rollup fetch while T4 consumer is attached",
  );
  assert.equal(await t2JoinPromise, null, "aborted T2 caller resolves to null promptly");
  resolveJoinedRollup();
  const joinedResult = await t4JoinPromise;
  assert.equal(joinedResult?.path, "dir-join", "T4 consumer receives completed rollup snapshot");
  assert.ok(
    treemapMapMod.peekWarmTreemapRollup(rcMb, "dir-join", false) !== null,
    "completed shared rollup must populate cache",
  );

  // Sole T2 consumer abort DOES abort the underlying fetch.
  const t2SoleCtrl = new AbortController();
  const t2SolePromise = treemapMapMod.warmTreemapRollup(rcMb, "dir-sole", false, {
    signal: t2SoleCtrl.signal,
  });
  t2SoleCtrl.abort();
  assert.equal(await t2SolePromise, null);
  assert.equal(
    soleUnderlyingAborted,
    true,
    "aborting the sole T2 consumer must abort the underlying rollup fetch",
  );

  // Path-scoped invalidation for an unrelated directory must NOT drop in-flight warmup.
  const unrelatedPromise = treemapMapMod.warmTreemapRollup(rcMb, "dir-keep", false);
  treemapMapMod.clearTreemapRollupCache(["dir-other/file.txt"], rcMb);
  resolveUnrelatedRollup();
  const keptResult = await unrelatedPromise;
  assert.equal(
    keptResult?.path,
    "dir-keep",
    "path-scoped invalidation for unrelated path must not drop in-flight warmup",
  );
  assert.ok(
    treemapMapMod.peekWarmTreemapRollup(rcMb, "dir-keep", false) !== null,
    "unrelated in-flight warmup must still populate cache",
  );

  // ── 5. Local counterparts warm even when autoRefreshHeld === true, and T2 stops on abort ──
  const heldCounterparts = [];
  const heldReqs = [];
  const heldT2Regs = [];
  let heldInFlight = 0;
  const heldFetch = async (url, init = {}) => {
    heldInFlight += 1;
    try {
      const u = String(url);
      heldReqs.push({ method: init.method ?? "GET", url: u });
      return await mockFetch(url, init);
    } finally {
      heldInFlight -= 1;
    }
  };
  const heldStore = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-held", repository: "github.com/octo/demo" }),
  });
  storeApi.registerPulseProjections(heldStore, {
    fetch: heldFetch,
    gitPollIntervalMs: 5,
    metadataPollIntervalMs: 5,
  });
  const heldMb = Object.assign(Object.create(mb), {
    objects: heldStore,
    autoRefreshHeld: () => true,
    prefetchCounterpart(page, opts) {
      heldCounterparts.push({ page, view: opts?.view ?? "" });
      return Promise.resolve();
    },
    fetchRollup: () => Promise.resolve(sampleTree),
    warmup: {
      registerWarmup(tier, id, fn, opts) {
        heldT2Regs.push({ tier, id, fn, opts });
        return () => {};
      },
    },
  });
  const heldHost = doc.createElement("div");
  const heldHandle = repoPulseMod.mountRepoPulsePanel(
    heldHost,
    { path: "" },
    { root: true, isGithub: true },
    heldMb,
    {},
  );
  await waitFor(
    () => heldInFlight === 0 && heldT2Regs.length > 0,
    "held overview mount + T2 registration",
  );
  const heldBeforeT2 = heldReqs.length;
  await heldT2Regs.shift().fn({ signal: new AbortController().signal, generation: 1 });
  assert.deepEqual(
    heldCounterparts,
    [
      { page: "/view/", view: "pulse" },
      { page: "/view/", view: "activity" },
      { page: "/view/", view: "contributors" },
    ],
    "local counterparts must still warm when autoRefreshHeld === true",
  );
  const ghCallsDuringHeldT2 = heldReqs
    .slice(heldBeforeT2)
    .filter((r) => r.url.startsWith("/api/plugin/github/"));
  assert.equal(
    ghCallsDuringHeldT2.length,
    0,
    "GitHub speculative projections must stay quiet when autoRefreshHeld === true",
  );
  heldHandle.dispose();

  // Aborting ctx.signal during folder:root-tabs stops subsequent steps immediately.
  const abortT2Regs = [];
  const abortSteps = [];
  let abortInFlight = 0;
  const abortFetch = async (url, init = {}) => {
    abortInFlight += 1;
    try {
      abortSteps.push(String(url));
      return await mockFetch(url, init);
    } finally {
      abortInFlight -= 1;
    }
  };
  const abortStore = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-abort-t2", repository: "github.com/octo/demo" }),
  });
  storeApi.registerPulseProjections(abortStore, {
    fetch: abortFetch,
    gitPollIntervalMs: 5,
    metadataPollIntervalMs: 5,
  });
  const abortCtrl = new AbortController();
  const abortMb = Object.assign(Object.create(mb), {
    objects: abortStore,
    prefetchCounterpart(_page, opts) {
      abortSteps.push(`counterpart:${opts?.view ?? ""}`);
      if (opts?.view === "pulse") {
        // Simulate T4 pauseForNavigation() aborting ctx.signal after first counterpart.
        abortCtrl.abort();
      }
      return Promise.resolve();
    },
    fetchRollup: () => {
      abortSteps.push("rollup");
      return Promise.resolve(sampleTree);
    },
    warmup: {
      registerWarmup(tier, id, fn, opts) {
        abortT2Regs.push({ tier, id, fn, opts });
        return () => {};
      },
    },
  });
  const abortHost = doc.createElement("div");
  const abortHandle = repoPulseMod.mountRepoPulsePanel(
    abortHost,
    { path: "" },
    { root: true, isGithub: true },
    abortMb,
    {},
  );
  await waitFor(
    () => abortInFlight === 0 && abortT2Regs.length > 0,
    "abort-t2 overview mount + T2 registration",
  );
  abortSteps.length = 0;
  await abortT2Regs.shift().fn({ signal: abortCtrl.signal, generation: 1 });
  assert.deepEqual(
    abortSteps,
    ["counterpart:pulse"],
    "aborting ctx.signal mid-T2 must stop immediately before remaining counterparts/rollups/projections",
  );
  abortHandle.dispose();

  overviewHandle.dispose();
  console.log("folder T2 warmup OK");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
