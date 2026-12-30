// Browserless state-machine and invariant test session for static/surface-store.js.
//
// Runs the production surface-store.js alongside production navigation.js
// (createPreviewPaneLifecycle) over a minimal DOM double to prove every
// ownership, claim-binding, single-disposal, two-tier budget, validator,
// cold-boot adoption, and bfcache invariant.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const navigationSource = fs.readFileSync(path.join(staticDir, "navigation.js"), "utf8");
const surfaceStoreSource = fs.readFileSync(path.join(staticDir, "surface-store.js"), "utf8");

class FakeClassList {
  constructor() {
    this._set = new Set();
  }
  add(...tokens) {
    for (const token of tokens) {
      if (token) {
        this._set.add(token);
      }
    }
  }
  remove(...tokens) {
    for (const token of tokens) {
      this._set.delete(token);
    }
  }
  contains(token) {
    return this._set.has(token);
  }
}

class FakeElement {
  constructor(tagName, id = "") {
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.classList = new FakeClassList();
    this.dataset = {};
    this.attributes = new Map();
    this.children = [];
    this.parentElement = null;
    this.parentNode = null;
    this.inert = false;
    this.scrollTop = 0;
    this.naturalWidth = 0;
    this.naturalHeight = 0;
    this.width = 0;
    this.height = 0;
  }

  get isConnected() {
    let cur = this;
    while (cur) {
      if (cur.tagName === "BODY" || cur.id === "preview-pane") {
        return true;
      }
      cur = cur.parentElement;
    }
    return false;
  }

  appendChild(child) {
    if (child.parentElement) {
      child.remove();
    }
    child.parentElement = this;
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  removeChild(child) {
    const idx = this.children.indexOf(child);
    if (idx !== -1) {
      this.children.splice(idx, 1);
      child.parentElement = null;
      child.parentNode = null;
    }
    return child;
  }

  remove() {
    if (this.parentElement) {
      this.parentElement.removeChild(this);
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  getElementsByTagName(tag) {
    const wantAll = tag === "*";
    const upper = tag.toUpperCase();
    const out = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (wantAll || child.tagName === upper) {
          out.push(child);
        }
        walk(child);
      }
    };
    walk(this);
    return out;
  }
}

function populateDomNodes(host, count) {
  for (let i = 0; i < count; i += 1) {
    host.appendChild(new FakeElement("div"));
  }
}

function createHarness(options = {}) {
  const pane = new FakeElement("div", "preview-pane");
  const windowListeners = new Map();
  const pageLabelEvents = [];
  const doc = {
    createElement(tag) {
      return new FakeElement(tag);
    },
    getElementById(id) {
      return id === "preview-pane" ? pane : null;
    },
  };

  const sandbox = {
    console,
    document: doc,
    Map,
    Set,
    Array,
    Object,
    Math,
    Number,
    String,
    Boolean,
    Error,
    TypeError,
    __metabrowserThemeEpoch: options.themeEpoch ?? 1,
    __metabrowserFontEpoch: options.fontEpoch ?? 1,
    __metabrowserPendingSurface: options.pendingSurface ?? null,
    MetabrowserPageLabels: {
      addressChanged() {},
      surfaceActivated(host) {
        pageLabelEvents.push(host?.dataset?.surfaceKey ?? null);
      },
    },
    addEventListener(type, listener) {
      const list = windowListeners.get(type) ?? [];
      list.push(listener);
      windowListeners.set(type, list);
    },
    removeEventListener(type, listener) {
      const list = windowListeners.get(type);
      if (list) {
        windowListeners.set(
          type,
          list.filter((fn) => fn !== listener),
        );
      }
    },
    dispatchWindowEvent(type, eventObj) {
      for (const listener of windowListeners.get(type) ?? []) {
        listener(eventObj);
      }
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;

  vm.createContext(sandbox);
  vm.runInContext(navigationSource, sandbox, { filename: "navigation.js" });
  vm.runInContext(surfaceStoreSource, sandbox, { filename: "surface-store.js" });

  return {
    sandbox,
    pane,
    doc,
    pageLabelEvents,
    SurfaceStore: sandbox.MetabrowserSurfaceStore,
    NavigationRoute: sandbox.MetabrowserNavigationRoute,
  };
}

function assertInvariants(pane, store) {
  const activeHosts = pane.children.filter(
    (el) => el.classList.contains("preview-surface-host") && el.dataset.surfaceState === "active",
  );
  const stagedHosts = pane.children.filter(
    (el) => el.classList.contains("preview-surface-host") && el.dataset.surfaceState === "staged",
  );
  assert.ok(activeHosts.length <= 1, `expected <= 1 active host, got ${activeHosts.length}`);
  assert.ok(stagedHosts.length <= 1, `expected <= 1 staged host, got ${stagedHosts.length}`);

  const active = store.active();
  if (active) {
    assert.equal(activeHosts.length, 1);
    assert.equal(activeHosts[0], active.host);
    assert.equal(active.host.inert, false);
    assert.equal(active.host.getAttribute("aria-hidden"), null);
    assert.equal(active.host.dataset.surfaceRetained, undefined);
    assert.equal(active.tier, "active");
  } else {
    assert.equal(activeHosts.length, 0);
  }

  for (const child of pane.children) {
    if (
      child.classList.contains("preview-surface-host") &&
      child.dataset.surfaceState === "suspended"
    ) {
      assert.equal(child.inert, true);
      assert.equal(child.getAttribute("aria-hidden"), "true");
      assert.equal(child.dataset.surfaceRetained, undefined);
    }
  }
}

function testHelpersAndWeight() {
  const { pane, SurfaceStore } = createHarness();
  assert.equal(SurfaceStore.activePreviewRoot(null), null);
  // Fallback when unwrapped
  assert.equal(SurfaceStore.activePreviewRoot(pane), pane);
  assert.equal(SurfaceStore.isActivePreviewHost(pane), true);
  assert.equal(SurfaceStore.isActivePreviewHost(null), false);

  const suspendedHost = new FakeElement("div");
  suspendedHost.classList.add("preview-surface-host");
  suspendedHost.dataset.surfaceState = "suspended";
  pane.appendChild(suspendedHost);

  const activeHost = new FakeElement("div");
  activeHost.classList.add("preview-surface-host");
  activeHost.dataset.surfaceState = "active";
  pane.appendChild(activeHost);

  assert.equal(SurfaceStore.activePreviewRoot(pane), activeHost);
  assert.equal(SurfaceStore.isActivePreviewHost(activeHost), true);
  assert.equal(SurfaceStore.isActivePreviewHost(suspendedHost), false);

  // Detached host check
  const detachedHost = new FakeElement("div");
  detachedHost.classList.add("preview-surface-host");
  detachedHost.dataset.surfaceState = "suspended";
  detachedHost.dataset.surfaceRetained = "true";
  const inner = new FakeElement("pre");
  const leaf = new FakeElement("span");
  inner.appendChild(leaf);
  detachedHost.appendChild(inner);

  assert.equal(SurfaceStore.isRetainedDetached(detachedHost), true);
  assert.equal(SurfaceStore.isRetainedDetached(leaf), true);
  assert.equal(SurfaceStore.isRetainedDetached(activeHost), false);
  assert.equal(SurfaceStore.isRetainedDetached(suspendedHost), false);

  // Disposed host overrides retained check
  detachedHost.dataset.surfaceDisposed = "true";
  assert.equal(SurfaceStore.isRetainedDetached(leaf), false);

  // Composite weight measurement
  const img = new FakeElement("img");
  img.naturalWidth = 100;
  img.naturalHeight = 50;
  const canvas = new FakeElement("canvas");
  canvas.width = 200;
  canvas.height = 100;
  activeHost.appendChild(img);
  activeHost.appendChild(canvas);
  const weight = SurfaceStore.measureWeight(activeHost, 4096);
  assert.deepEqual(
    { ...weight },
    {
      domNodes: 2,
      rawPayloadBytes: 4096,
      backingBytes: 100 * 50 * 4 + 200 * 100 * 4,
    },
  );

  return { ok: true, weight };
}

function testClaimBoundTransitionsAndPaneAttrs() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const events = [];

  const placeholder = new FakeElement("div");
  placeholder.classList.add("loading");
  pane.appendChild(placeholder);

  const store = SurfaceStore.create({
    pane,
    previewPane,
    onSyncPane: () => events.push("syncPane"),
    onActivated: (entry) => events.push(`activated:${entry.key}`),
  });

  // Stage & commit file A
  const claimA = previewPane.claim("file", { folder: false, path: "a.py" });
  const stageA = store.stage({ key: "file::a.py", tab: "files", kind: "text", claim: claimA });
  assertInvariants(pane, store);
  assert.equal(store.stats().stagedKey, "file::a.py");

  const entryA = store.commit(stageA, {
    validator: { etag: '"a1"', sourceScope: "fs", trustMode: "active" },
    activeViewId: "source",
    paneAttrs: {
      activeView: "source",
      renderedPath: "a.py",
      printable: "true",
      printProfile: "code",
    },
    previewOwner: "file",
    lifecycle: {
      suspend: (r) => events.push(`suspend:a:${r}`),
      resume: (ctx) => events.push(`resume:a:${ctx.themeEpochChanged}:${ctx.fontEpochChanged}`),
      dispose: () => events.push("dispose:a"),
    },
  });
  assert.ok(entryA);
  assertInvariants(pane, store);
  assert.equal(previewPane.snapshot().phase, "content");
  assert.equal(pane.dataset.renderedPath, "a.py");
  assert.equal(pane.dataset.activeView, "source");
  assert.equal(pane.dataset.previewOwner, "file");
  // Startup placeholder was cleared on commit
  assert.equal(pane.children.includes(placeholder), false);

  // Double commit returns null without side effects
  assert.equal(store.commit(stageA, {}), null);

  // Scroll file A before switching to a Pull Request
  pane.scrollTop = 420;

  // Stage a stale claim and supersede it before commit
  const claimStale = previewPane.claim("file", { folder: false, path: "stale.py" });
  const stageStale = store.stage({
    key: "file::stale.py",
    tab: "files",
    kind: "text",
    claim: claimStale,
  });
  let staleDisposed = 0;
  stageStale.disposers.push(() => {
    staleDisposed += 1;
  });

  // New claim supersedes claimStale
  const claimPr = previewPane.claim("pull-request");
  assert.equal(store.commit(stageStale, {}), null);
  assert.equal(staleDisposed, 1);
  assert.equal(stageStale.cancelled, true);
  assert.equal(pane.children.includes(stageStale.host), false);
  assertInvariants(pane, store);

  // Commit pull request 42 (preferDetached = true by default for pull-request)
  const stagePr = store.stage({
    key: "pull:42",
    tab: "pulls",
    kind: "pull-request",
    claim: claimPr,
  });
  const entryPr = store.commit(stagePr, {
    paneAttrs: {},
    previewOwner: "pull-request",
    lifecycle: {
      suspend: (r) => events.push(`suspend:pr:${r}`),
      resume: () => events.push("resume:pr"),
      dispose: () => events.push("dispose:pr"),
    },
  });
  assert.ok(entryPr);
  assertInvariants(pane, store);
  // File A suspended into Tier 1 (text is not preferDetached) and saved scrollTop
  assert.equal(entryA.tier, "connected-hidden");
  assert.equal(entryA.scrollTop, 420);
  // Non-file surface explicitly cleared renderedPath
  assert.equal(pane.dataset.renderedPath, undefined);
  assert.equal(pane.dataset.previewOwner, "pull-request");

  // Resume file A with a stale claim -> rejected
  assert.equal(store.resume("file::a.py", { claim: claimA }), null);
  assert.equal(store.active().key, "pull:42");

  // Resume file A with a valid new claim after themeEpoch advances
  const claimA2 = previewPane.claim("file", { folder: false, path: "a.py" });
  store.reconfigure({ getThemeEpoch: () => 2, getFontEpoch: () => 1 });
  const resumedA = store.resume("file::a.py", { claim: claimA2 });
  assert.equal(resumedA, entryA);
  assertInvariants(pane, store);
  assert.equal(pane.scrollTop, 420);
  assert.equal(pane.dataset.renderedPath, "a.py");
  assert.equal(pane.dataset.previewOwner, "file");
  assert.equal(previewPane.snapshot().phase, "content");
  // Pull request 42 demoted directly to Tier 2 detached on suspend!
  assert.equal(entryPr.tier, "detached");
  assert.equal(entryPr.host.parentElement, null);
  assert.equal(entryPr.host.dataset.surfaceRetained, "true");
  assert.equal(SurfaceStore.isRetainedDetached(entryPr.host), true);

  // Resume pull request 42 from Tier 2 detached with restoreScroll: false (e.g. #fragment)
  const claimPr2 = previewPane.claim("pull-request");
  pane.scrollTop = 999;
  const resumedPr = store.resume("pull:42", { claim: claimPr2, restoreScroll: false });
  assert.equal(resumedPr, entryPr);
  assert.equal(entryPr.host.parentElement, pane);
  assert.equal(entryPr.host.dataset.surfaceRetained, undefined);
  assert.equal(pane.scrollTop, 999);
  assertInvariants(pane, store);

  assert.ok(events.includes("resume:a:true:false"));
  return { ok: true, events };
}

function testSingleDisposalAndReentrancy() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const disposeErrors = [];
  let store;
  store = SurfaceStore.create({
    pane,
    previewPane,
    onDisposeError: (err) => disposeErrors.push(String(err)),
  });

  // Non-retainable kind (pdf) disposes on suspend/commit
  const c1 = previewPane.claim("file", { folder: false, path: "doc.pdf" });
  const s1 = store.stage({ key: "file::doc.pdf", tab: "files", kind: "pdf", claim: c1 });
  let pdfDisposeCount = 0;
  store.commit(s1, {
    lifecycle: {
      dispose: () => {
        pdfDisposeCount += 1;
      },
    },
  });
  assert.equal(store.active().retainable, false);

  // Markdown surface that is detached on suspend; verify dataset.surfaceRetained is cleared BEFORE dispose
  const c2 = previewPane.claim("file", { folder: false, path: "README.md" });
  const s2 = store.stage({ key: "file::README.md", tab: "files", kind: "markdown", claim: c2 });
  const mdChild = new FakeElement("p");
  s2.host.appendChild(mdChild);
  let mdDisposeCount = 0;
  let retainedDuringDispose = null;
  let secondDisposerRan = false;
  store.commit(s2, {
    lifecycle: {
      dispose: () => {
        mdDisposeCount += 1;
        retainedDuringDispose = SurfaceStore.isRetainedDetached(mdChild);
        // Re-entrant eviction and disposeAll must NOT double-dispose!
        store.evict("file::README.md");
        store.disposeAll();
        throw new Error("boom in lifecycle.dispose");
      },
    },
    disposers: [
      () => {
        secondDisposerRan = true;
      },
    ],
  });
  // PDF was disposed when README.md committed
  assert.equal(pdfDisposeCount, 1);
  assert.equal(store.acquire("file::doc.pdf"), null);

  // Suspend README.md -> goes to Tier 2 detached
  store.suspendActive("tab-switch");
  assert.equal(store.active(), null);
  assert.equal(SurfaceStore.isRetainedDetached(mdChild), true);
  // Idempotent suspendActive when already null
  store.suspendActive("again");

  // Evict README.md -> clears surfaceRetained BEFORE running dispose, runs once despite re-entrancy & throw
  const evicted = store.evict("file::README.md");
  assert.equal(evicted, 1);
  assert.equal(mdDisposeCount, 1);
  assert.equal(retainedDuringDispose, false);
  assert.equal(secondDisposerRan, true);
  assert.equal(disposeErrors.length, 1);
  assert.equal(store.acquire("file::README.md"), null);
  assertInvariants(pane, store);

  // Evicting the active surface resets active() to null
  const c3 = previewPane.claim("file", { folder: false, path: "live.txt" });
  const s3 = store.stage({ key: "file::live.txt", tab: "files", kind: "text", claim: c3 });
  store.commit(s3, {});
  assert.equal(store.active().key, "file::live.txt");
  assert.equal(store.evict("file::live.txt"), 1);
  assert.equal(store.active(), null);
  assertInvariants(pane, store);

  // Faulty suspend() hook disposes the surface cleanly instead of leaving half-suspended state
  const c4 = previewPane.claim("file", { folder: false, path: "bad.txt" });
  const s4 = store.stage({ key: "file::bad.txt", tab: "files", kind: "text", claim: c4 });
  let badDisposed = 0;
  store.commit(s4, {
    lifecycle: {
      suspend: () => {
        throw new Error("suspend failure");
      },
      dispose: () => {
        badDisposed += 1;
      },
    },
  });
  store.suspendActive("leave");
  assert.equal(badDisposed, 1);
  assert.equal(store.acquire("file::bad.txt"), null);
  assertInvariants(pane, store);

  return { ok: true, disposeErrors: disposeErrors.length };
}

function testTwoTierBudgetsPinsAndTreemapZeroCanvas() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const evictedKeys = [];

  const store = SurfaceStore.create({
    pane,
    previewPane,
    budgets: {
      maxConnectedSurfaces: 2,
      maxConnectedDomNodes: 50,
      maxRetainedSurfaces: 4,
      maxRetainedDomNodes: 200,
      maxRetainedRawBytes: 1000,
      maxRetainedBackingBytes: 10_000,
      maxSingleSurfaceDomNodes: 100,
      maxSingleSurfaceRawBytes: 600,
    },
  });

  function mount({ key, tab = "files", kind = "text", nodes = 5, raw = 100, lifecycle = {} }) {
    const claim = previewPane.claim("file", { folder: false, path: key });
    const st = store.stage({ key, tab, kind, claim });
    populateDomNodes(st.host, nodes);
    const entry = store.commit(st, {
      rawPayloadBytes: raw,
      lifecycle: {
        ...lifecycle,
        dispose: () => {
          evictedKeys.push(key);
          lifecycle.dispose?.();
        },
      },
    });
    assertInvariants(pane, store);
    return entry;
  }

  // Pin 3 tabs: files:f1, pulls:p1, issues:i1
  const f1 = mount({ key: "file::f1", tab: "files", nodes: 10, raw: 100 });
  const p1 = mount({ key: "pulls:list", tab: "pulls", kind: "pull-request-list", nodes: 10 });
  const i1 = mount({ key: "issues:list", tab: "issues", kind: "issue-list", nodes: 10 });
  // Now i1 is active, f1 and p1 are Tier 1 connected-hidden (2 <= maxConnectedSurfaces=2)
  assert.equal(f1.tier, "connected-hidden");
  assert.equal(p1.tier, "connected-hidden");
  assert.equal(i1.tier, "active");

  // Mount f2 on files tab -> f1 becomes UNPINNED (files tab pin moves to f2)
  // Now 3 suspended connected surfaces (f1 unpinned, p1 pinned, i1 pinned) > maxConnectedSurfaces=2
  // Unpinned f1 MUST demote to Tier 2 before pinned p1 or i1!
  const f2 = mount({ key: "file::f2", tab: "files", nodes: 10, raw: 100 });
  assert.equal(f1.tier, "detached");
  assert.equal(p1.tier, "connected-hidden");
  assert.equal(i1.tier, "connected-hidden");
  assert.equal(f2.tier, "active");

  // Mount f3 on files tab -> totalSurfaces=5 > maxRetainedSurfaces=4
  // Unpinned f1 (oldest unpinned) MUST be evicted before pinned p1/i1 or newer f2!
  const f3 = mount({ key: "file::f3", tab: "files", nodes: 10, raw: 100 });
  assert.deepEqual(evictedKeys, ["file::f1"]);
  assert.equal(store.acquire("file::f1"), null);
  assert.ok(store.acquire("pulls:list"));
  assert.ok(store.acquire("issues:list"));
  assert.ok(store.acquire("file::f2"));
  assert.equal(f3.tier, "active");

  // Single-surface ceiling: surface exceeding maxSingleSurfaceRawBytes (600) disposes on leave
  const huge = mount({ key: "file::huge", tab: "files", nodes: 5, raw: 900 });
  assert.equal(huge.tier, "active");
  store.suspendActive("leave-huge");
  assert.equal(store.acquire("file::huge"), null);
  assert.ok(evictedKeys.includes("file::huge"));

  // Treemap zeroCanvas() on suspend: canvas backing drops from 40,000 bytes (over cap) to 0 on suspend!
  const cTree = previewPane.claim("file", { folder: true, path: "root" });
  const sTree = store.stage({ key: "file::root", tab: "files", kind: "folder", claim: cTree });
  const canvas = new FakeElement("canvas");
  canvas.width = 100;
  canvas.height = 100; // 40,000 bytes > maxRetainedBackingBytes (10,000)
  sTree.host.appendChild(canvas);
  const treeEntry = store.commit(sTree, {
    lifecycle: {
      suspend: () => {
        canvas.width = 0;
        canvas.height = 0;
      },
    },
  });
  assert.equal(treeEntry.weight.backingBytes, 40_000);
  store.suspendActive("leave-treemap");
  // Because zeroCanvas ran in suspend(), weight re-measured to 0 backing bytes -> retained!
  assert.equal(store.acquire("file::root"), treeEntry);
  assert.equal(treeEntry.weight.backingBytes, 0);

  // clearPins() clears all tab pins
  store.clearPins();
  assert.deepEqual({ ...store.stats().pinnedKeys }, {});

  // clearHomePins({ preserveCleanRoot: true }) clears tab pins and ONLY preserves the
  // clean root folder surface (`fileSurfaceKey("")`); `pulls:list` and `issues:list` are
  // still evicted/dirtied on Home, and default clearHomePins() evicts the root too.
  {
    const { pane: hPane, SurfaceStore: HStore, NavigationRoute: HNav } = createHarness();
    const hPreview = HNav.createPreviewPaneLifecycle();
    const hStore = HStore.create({ pane: hPane, previewPane: hPreview });
    const cRoot = hPreview.claim("file", { folder: true, path: "" });
    const sRoot = hStore.stage({
      key: HStore.fileSurfaceKey(""),
      tab: "files",
      kind: "folder",
      claim: cRoot,
    });
    const rootEntry = hStore.commit(sRoot, {
      validator: { sourceScope: HStore.fileSurfaceScope(), trustMode: HStore.currentTrustMode() },
    });
    const cPulls = hPreview.claim("pull-request");
    const sPulls = hStore.stage({
      key: "pulls:list",
      tab: "pulls",
      kind: "pull-request-list",
      claim: cPulls,
    });
    hStore.commit(sPulls, {});
    const cIssues = hPreview.claim("issue");
    const sIssues = hStore.stage({
      key: "issues:list",
      tab: "issues",
      kind: "issue-list",
      claim: cIssues,
    });
    const issuesEntry = hStore.commit(sIssues, {});

    hStore.clearHomePins({ preserveCleanRoot: true });
    assert.deepEqual({ ...hStore.stats().pinnedKeys }, {});
    assert.equal(hStore.acquire(HStore.fileSurfaceKey("")), rootEntry);
    assert.equal(rootEntry.validator.revalidateFile, false);
    assert.equal(rootEntry.validator.rerenderRequired, false);
    // pulls:list (inactive) must be evicted and issues:list (active) must be marked dirty!
    assert.equal(hStore.acquire("pulls:list"), null);
    assert.equal(issuesEntry.validator.revalidateFile, true);
    assert.equal(issuesEntry.validator.rerenderRequired, true);

    // Without preserveCleanRoot, root is evicted too.
    hStore.clearHomePins();
    assert.equal(hStore.acquire(HStore.fileSurfaceKey("")), null);
    assertInvariants(hPane, hStore);
  }

  return { ok: true, evictedKeys, stats: store.stats() };
}

function testMarkDirtyDependentPaths() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const store = SurfaceStore.create({ pane, previewPane });

  const c1 = previewPane.claim("file", { folder: false, path: "docs/guide.md" });
  const s1 = store.stage({
    key: "file:fs:docs/guide.md",
    tab: "files",
    kind: "markdown",
    claim: c1,
  });
  const e1 = store.commit(s1, {
    validator: {
      etag: '"md-1"',
      sourceScope: "fs",
      dependentPaths: new Set(["docs/hero.png", "docs/snippet.md"]),
    },
  });

  const c2 = previewPane.claim("file", { folder: false, path: "src/app.py" });
  const s2 = store.stage({
    key: "file:fs:src/app.py",
    tab: "files",
    kind: "text",
    claim: c2,
  });
  const e2 = store.commit(s2, {
    validator: { etag: '"py-1"', sourceScope: "fs" },
  });

  // Embedded image edited -> predicate marks dependent markdown surface with both flags
  const markedDep = store.markDirty(
    (entry) => entry.validator.dependentPaths?.has("docs/hero.png"),
    {
      revalidateFile: true,
      rerenderRequired: true,
    },
  );
  assert.equal(markedDep, 1);
  assert.equal(e1.validator.revalidateFile, true);
  assert.equal(e1.validator.rerenderRequired, true);
  assert.equal(e2.validator.revalidateFile, false);
  assert.equal(e2.validator.rerenderRequired, false);

  // Direct key markDirty sets only revalidateFile
  const markedKey = store.markDirty("file:fs:src/app.py", { revalidateFile: true });
  assert.equal(markedKey, 1);
  assert.equal(e2.validator.revalidateFile, true);
  assert.equal(e2.validator.rerenderRequired, false);

  return { ok: true };
}

function testColdBootAutoAdoptAndBfcache() {
  const coldHost = new FakeElement("div");
  coldHost.classList.add("preview-surface-host");
  coldHost.dataset.surfaceState = "active";
  const coldEvents = [];

  const pendingSurface = {
    host: coldHost,
    key: "file:fs:README.md",
    tab: "files",
    kind: "markdown",
    paneAttrs: { activeView: "rendered", renderedPath: "README.md", printable: "true" },
    previewOwner: "file",
    lifecycle: {
      suspend: (r) => coldEvents.push(`cold:suspend:${r}`),
      resume: (ctx) =>
        coldEvents.push(
          `cold:resume:${ctx.reason}:${ctx.themeEpochChanged}:${ctx.fontEpochChanged}`,
        ),
      dispose: () => coldEvents.push("cold:dispose"),
    },
  };

  const { sandbox, pane, pageLabelEvents, SurfaceStore, NavigationRoute } = createHarness({
    pendingSurface,
  });
  // Global slot was auto-adopted and cleared on script load!
  assert.equal(sandbox.__metabrowserPendingSurface, null);

  const shellStore = SurfaceStore.shell();
  assert.equal(shellStore.active()?.key, "file:fs:README.md");
  assert.equal(pane.dataset.renderedPath, "README.md");
  // B8: cold-boot adopt() invokes MetabrowserPageLabels.surfaceActivated(host)
  assert.deepEqual(pageLabelEvents, ["file:fs:README.md"]);
  assertInvariants(pane, shellStore);

  // Stage and commit a second surface so README.md becomes a retained non-active entry
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  shellStore.reconfigure({ previewPane });
  const c2 = previewPane.claim("file", { folder: false, path: "main.py" });
  const s2 = shellStore.stage({ key: "file:fs:main.py", tab: "files", kind: "text", claim: c2 });
  const mainEvents = [];
  shellStore.commit(s2, {
    lifecycle: {
      suspend: (r) => mainEvents.push(`main:suspend:${r}`),
      resume: (ctx) =>
        mainEvents.push(
          `main:resume:${ctx.reason}:${ctx.themeEpochChanged}:${ctx.fontEpochChanged}`,
        ),
      dispose: () => mainEvents.push("main:dispose"),
    },
  });
  assert.equal(shellStore.stats().totalSurfaces, 2);

  // bfcache pagehide (persisted: true) -> suspends active once (idempotent on duplicate)
  sandbox.dispatchWindowEvent("pagehide", { persisted: true });
  sandbox.dispatchWindowEvent("pagehide", { persisted: true });
  assert.deepEqual(mainEvents, ["main:suspend:bfcache"]);
  // Active entry remains mounted for bfcache snapshot
  assert.equal(shellStore.active().key, "file:fs:main.py");

  // pageshow (persisted: false) -> no-op
  sandbox.dispatchWindowEvent("pageshow", { persisted: false });
  assert.deepEqual(mainEvents, ["main:suspend:bfcache"]);

  // Bump fontEpoch while in bfcache, then restore via pageshow (persisted: true)
  sandbox.__metabrowserFontEpoch = 2;
  sandbox.dispatchWindowEvent("pageshow", { persisted: true });
  sandbox.dispatchWindowEvent("pageshow", { persisted: true });
  assert.deepEqual(mainEvents, ["main:suspend:bfcache", "main:resume:bfcache:false:true"]);

  // Non-persisted pagehide (unload) -> disposes non-active surfaces, keeps active
  sandbox.dispatchWindowEvent("pagehide", { persisted: false });
  assert.equal(shellStore.acquire("file:fs:README.md"), null);
  assert.ok(coldEvents.includes("cold:dispose"));
  assert.equal(shellStore.active()?.key, "file:fs:main.py");

  return { ok: true, coldEvents, mainEvents };
}

function testResumeSameEntryAndThrowRecovery() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const disposeErrors = [];
  let syncCalls = 0;

  const store = SurfaceStore.create({
    pane,
    previewPane,
    onSyncPane: () => {
      syncCalls += 1;
    },
    onDisposeError: (err) => disposeErrors.push(String(err)),
  });

  // A4a: Same-entry resume preserves live scrollTop and does NOT re-invoke lifecycle.resume()
  const c1 = previewPane.claim("file", { folder: false, path: "doc.md" });
  const s1 = store.stage({ key: "file:fs:doc.md", tab: "files", kind: "markdown", claim: c1 });
  let resumeCalls = 0;
  const entryA = store.commit(s1, {
    paneAttrs: {
      activeView: "rendered",
      renderedPath: "doc.md",
      printable: "true",
      printProfile: "doc",
      renderRuntime: "kpress",
      kpressEnabled: "true",
    },
    previewOwner: "file",
    lifecycle: {
      resume: () => {
        resumeCalls += 1;
      },
    },
  });
  assert.equal(syncCalls, 1);
  // Seed a stale saved scrollTop, then scroll live pane to a different position
  entryA.scrollTop = 120;
  pane.scrollTop = 640;

  const c1Again = previewPane.claim("file", { folder: false, path: "doc.md" });
  const sameResumed = store.resume("file:fs:doc.md", { claim: c1Again });
  assert.equal(sameResumed, entryA);
  assert.equal(pane.scrollTop, 640, "same-entry resume must not overwrite live scrollTop");
  assert.equal(resumeCalls, 0, "same-entry resume must not re-invoke lifecycle.resume()");
  assert.equal(previewPane.snapshot().phase, "content");
  assert.equal(syncCalls, 2);
  assertInvariants(pane, store);

  // A4b: Throwing lifecycle.resume() evicts entry, clears ALL mirrored paneAttrs,
  // and leaves #preview-pane empty & unsettled (NOT "content") for clean fallback.
  const c2 = previewPane.claim("file", { folder: false, path: "broken.md" });
  const s2 = store.stage({ key: "file:fs:broken.md", tab: "files", kind: "markdown", claim: c2 });
  let brokenDisposed = 0;
  store.commit(s2, {
    paneAttrs: {
      activeView: "rendered",
      renderedPath: "broken.md",
      printable: "false",
      printProfile: "doc",
      renderRuntime: "kpress",
      kpressEnabled: "true",
    },
    previewOwner: "file",
    lifecycle: {
      resume: () => {
        throw new Error("resume explosion");
      },
      dispose: () => {
        brokenDisposed += 1;
      },
    },
  });
  pane.scrollTop = 310;
  // Suspend broken.md by switching back to doc.md
  const cBack = previewPane.claim("file", { folder: false, path: "doc.md" });
  store.resume("file:fs:doc.md", { claim: cBack });
  assert.equal(store.acquire("file:fs:broken.md").scrollTop, 310);

  // Now attempt to resume broken.md -> throws in lifecycle.resume()
  const cBrokenResume = previewPane.claim("file", { folder: false, path: "broken.md" });
  assert.equal(previewPane.snapshot().phase, "loading");
  const failed = store.resume("file:fs:broken.md", { claim: cBrokenResume });
  assert.equal(failed, null);
  assert.equal(brokenDisposed, 1);
  assert.equal(disposeErrors.length, 1);
  assert.equal(store.acquire("file:fs:broken.md"), null);
  assert.equal(store.active(), null);
  assert.equal(
    previewPane.snapshot().phase,
    "loading",
    "throwing resume must NOT leave previewPane settled as content",
  );
  assert.equal(previewPane.isCurrent(cBrokenResume), true);
  assert.equal(pane.dataset.renderedPath, undefined);
  assert.equal(pane.dataset.printable, undefined);
  assert.equal(pane.dataset.printProfile, undefined);
  assert.equal(pane.dataset.activeView, undefined);
  assert.equal(pane.dataset.renderRuntime, undefined);
  assert.equal(pane.dataset.kpressEnabled, undefined);
  assert.equal(pane.dataset.previewOwner, undefined);
  assert.equal(pane.scrollTop, 0);
  assertInvariants(pane, store);

  return { ok: true };
}

function testMountUnmanagedClearsAllMirroredAttrsAndEvictFile() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const store = SurfaceStore.create({ pane, previewPane });

  // A5: Mount a non-printable file with all 6 mirrored dataset attrs, then mountUnmanaged()
  const c1 = previewPane.claim("file", { folder: false, path: "chart.md" });
  const s1 = store.stage({ key: "file:fs:chart.md", tab: "files", kind: "markdown", claim: c1 });
  store.commit(s1, {
    paneAttrs: {
      activeView: "rendered",
      renderedPath: "chart.md",
      printable: "false",
      printProfile: "plain",
      renderRuntime: "kpress",
      kpressEnabled: "true",
    },
    previewOwner: "file",
  });
  assert.equal(pane.dataset.printable, "false");
  assert.equal(pane.dataset.printProfile, "plain");
  assert.equal(pane.dataset.activeView, "rendered");
  assert.equal(pane.dataset.renderRuntime, "kpress");
  assert.equal(pane.dataset.kpressEnabled, "true");
  assert.equal(pane.dataset.renderedPath, "chart.md");

  const prNode = new FakeElement("section");
  store.mountUnmanaged(pane, prNode, "tab-switch");
  assert.equal(pane.dataset.renderedPath, undefined);
  assert.equal(pane.dataset.printable, undefined);
  assert.equal(pane.dataset.printProfile, undefined);
  assert.equal(pane.dataset.activeView, undefined);
  assert.equal(pane.dataset.renderRuntime, undefined);
  assert.equal(pane.dataset.kpressEnabled, undefined);

  // Even with no active managed entry, mountUnmanaged clears leaked pane attrs
  pane.dataset.printable = "false";
  pane.dataset.kpressEnabled = "true";
  store.mountUnmanaged(pane, new FakeElement("div"), "handoff");
  assert.equal(pane.dataset.printable, undefined);
  assert.equal(pane.dataset.kpressEnabled, undefined);

  // A12: evictFile(path) matches paneAttrs.renderedPath even when host.dataset.renderedPath is absent
  const c2 = previewPane.claim("file", { folder: false, path: "only-pane-attr.txt" });
  const s2 = store.stage({
    key: "file:fs:only-pane-attr.txt",
    tab: "files",
    kind: "text",
    claim: c2,
  });
  store.commit(s2, {
    paneAttrs: { renderedPath: "only-pane-attr.txt" },
  });
  assert.equal(s2.host.dataset.renderedPath, undefined);
  assert.equal(store.evictFile("only-pane-attr.txt"), 1);
  assert.equal(store.acquire("file:fs:only-pane-attr.txt"), null);

  return { ok: true };
}

function testResumeScrollOrderingAndSyncOnce() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const order = [];
  let syncCalls = 0;

  const store = SurfaceStore.create({
    pane,
    previewPane,
    onSyncPane: () => {
      syncCalls += 1;
    },
  });

  // Mount file A and scroll to 480
  const cA = previewPane.claim("file", { folder: false, path: "a.md" });
  const sA = store.stage({ key: "file:fs:a.md", tab: "files", kind: "markdown", claim: cA });
  const entryA = store.commit(sA, {
    validator: { etag: '"a1"', sourceScope: "fs", trustMode: "active" },
    paneAttrs: { renderedPath: "a.md", activeView: "rendered" },
    lifecycle: {
      suspend: () => order.push(`suspend:a:scroll=${pane.scrollTop}`),
      resume: () => order.push(`resume:a:scroll=${pane.scrollTop}`),
    },
  });
  pane.scrollTop = 480;

  // Mount file B (suspends A at scrollTop=480) and scroll B to 720
  const cB = previewPane.claim("file", { folder: false, path: "b.md" });
  const sB = store.stage({ key: "file:fs:b.md", tab: "files", kind: "markdown", claim: cB });
  const entryB = store.commit(sB, {
    validator: { etag: '"b1"', sourceScope: "fs", trustMode: "active" },
    paneAttrs: { renderedPath: "b.md", activeView: "rendered" },
    lifecycle: {
      suspend: () => order.push(`suspend:b:scroll=${pane.scrollTop}`),
      resume: () => order.push(`resume:b:scroll=${pane.scrollTop}`),
    },
  });
  assert.equal(entryA.scrollTop, 480);
  pane.scrollTop = 720;

  // B1 & C3: Resume file A via resumeFile where onBeforeResume clobbers pane.scrollTop = 0!
  // Outgoing B MUST snapshot scrollTop=720 & suspend BEFORE onBeforeResume runs,
  // and incoming A MUST restore scrollTop=480 BEFORE lifecycle.resume() runs!
  order.length = 0;
  syncCalls = 0;
  const cA2 = previewPane.claim("file", { folder: false, path: "a.md" });
  const resumed = store.resumeFile(entryA, {
    mode: "clean",
    preview: pane,
    claim: cA2,
    active: false,
    cached: true,
    etag: '"a1"',
    hasFragment: false,
    isCurrent: () => previewPane.isCurrent(cA2),
    onBeforeResume: () => {
      order.push(`beforeResume:bSaved=${entryB.scrollTop}`);
      pane.scrollTop = 0;
    },
    showTab: () => {},
  });
  assert.equal(resumed, true);
  assert.equal(entryB.scrollTop, 720, "outgoing scrollTop captured before onBeforeResume");
  assert.equal(pane.scrollTop, 480, "incoming scrollTop restored");
  assert.deepEqual(order, [
    "suspend:b:scroll=720",
    "beforeResume:bSaved=720",
    "resume:a:scroll=480",
  ]);
  assert.equal(syncCalls, 1, "onSyncPane called once per resumeFile activation");

  // suppressScrollRestore: true preserves current scrollTop
  const cB2 = previewPane.claim("file", { folder: false, path: "b.md" });
  pane.scrollTop = 99;
  store.resume("file:fs:b.md", { claim: cB2, suppressScrollRestore: true });
  assert.equal(pane.scrollTop, 99);

  return { ok: true, order };
}

function testRetainableAllowlistStageCurrentAndUpdateMeta() {
  const { pane, pageLabelEvents, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const store = SurfaceStore.create({ pane, previewPane });

  // B4: Explicit RETAINABLE_FILE_KINDS allowlist
  for (const allowed of [
    "markdown",
    "text",
    "image",
    "folder",
    "delimited",
    "structured",
    "mermaid",
  ]) {
    assert.equal(SurfaceStore.RETAINABLE_FILE_KINDS.has(allowed), true, `${allowed} allowed`);
    assert.equal(SurfaceStore.isRetainableFile(allowed), true, `isRetainableFile(${allowed})`);
  }
  for (const rejected of [
    "pdf",
    "html",
    "agent-log",
    "event-log",
    "binary",
    "softschema",
    "custom-third-party",
    "error",
    "",
  ]) {
    assert.equal(SurfaceStore.RETAINABLE_FILE_KINDS.has(rejected), false, `${rejected} rejected`);
    assert.equal(SurfaceStore.isRetainableFile(rejected), false, `isRetainableFile(${rejected})`);
  }
  // activeFiles still blocks retention even for allowlisted kinds
  assert.equal(SurfaceStore.isRetainableFile("text", "live.log", new Set(["live.log"])), false);

  // Stage a non-allowlisted file kind -> retainable defaults to false unless opted in
  const cLog = previewPane.claim("file", { folder: false, path: "run.jsonl" });
  const sLog = store.stage({
    key: "file:fs:run.jsonl",
    tab: "files",
    kind: "agent-log",
    claim: cLog,
  });
  assert.equal(sLog.retainable, false);
  store.cancelStage(sLog);

  const cOptIn = previewPane.claim("file", { folder: false, path: "custom.x" });
  const sOptIn = store.stage({
    key: "file:fs:custom.x",
    tab: "files",
    kind: "custom-third-party",
    claim: cOptIn,
    retainable: true,
  });
  assert.equal(sOptIn.retainable, true);
  store.cancelStage(sOptIn);

  // B5: isStageCurrent(host) checks exact stage host & claim currency
  const cSt = previewPane.claim("file", { folder: false, path: "notes.md" });
  const st = store.stage({ key: "file:fs:notes.md", tab: "files", kind: "markdown", claim: cSt });
  assert.equal(store.isStageCurrent(st.host), true);
  assert.equal(store.isStageCurrent(new FakeElement("div")), false);
  assert.equal(store.isStageCurrent(null), false);

  // C6: updateEntryMeta works on staged host and carries through commit()!
  assert.equal(
    store.updateEntryMeta(st.host, {
      preferDetached: true,
      dependentPaths: ["assets/a.png"],
      rawPayloadBytes: 2048,
      deltaRawPayloadBytes: 512,
    }),
    true,
  );
  const entry = store.commit(st, {
    validator: { dependentPaths: new Set(["assets/b.png"]) },
  });
  assert.equal(store.isStageCurrent(st.host), false, "committed stage is no longer current");
  assert.equal(entry.preferDetached, true);
  assert.equal(entry.weight.rawPayloadBytes, 2560);
  assert.equal(entry.validator.dependentPaths.has("assets/a.png"), true);
  assert.equal(entry.validator.dependentPaths.has("assets/b.png"), true);

  // Superseded claim makes isStageCurrent return false
  const cSt2 = previewPane.claim("file", { folder: false, path: "x.txt" });
  const st2 = store.stage({ key: "file:fs:x.txt", tab: "files", kind: "text", claim: cSt2 });
  assert.equal(store.isStageCurrent(st2.host), true);
  const cSupersede = previewPane.claim("file", { folder: false, path: "y.txt" });
  assert.equal(store.isStageCurrent(st2.host), false, "superseded claim -> isStageCurrent false");

  // Commit y.txt (text, starts Tier 1 when suspended) and test updateEntryMeta on active & suspended hosts
  const stY = store.stage({ key: "file:fs:y.txt", tab: "files", kind: "text", claim: cSupersede });
  const entryY = store.commit(stY, { rawPayloadBytes: 100 });
  // Update active entry via deltaRawPayloadBytes (like loadMoreCurrentText)
  assert.equal(store.updateEntryMeta(entryY.host, { deltaRawPayloadBytes: 400 }), true);
  assert.equal(entryY.weight.rawPayloadBytes, 500);
  // Suspend y.txt -> enters Tier 1 connected-hidden
  store.suspendActive("leave-y");
  assert.equal(entryY.tier, "connected-hidden");
  // Update SUSPENDED entry: adding preferDetached: true immediately demotes Tier 1 -> Tier 2 detached!
  assert.equal(
    store.updateEntryMeta(entryY.host, {
      preferDetached: true,
      dependentPaths: ["sub/dep.svg"],
      deltaRawPayloadBytes: 250,
    }),
    true,
  );
  assert.equal(entryY.tier, "detached", "suspended entry demoted when preferDetached becomes true");
  assert.equal(entryY.weight.rawPayloadBytes, 750);
  assert.equal(entryY.validator.dependentPaths.has("sub/dep.svg"), true);
  // Unknown host returns false
  assert.equal(store.updateEntryMeta(new FakeElement("div"), { rawPayloadBytes: 10 }), false);

  // A7: markDirty(predicate) with omitted flags defaults to marking dirty
  assert.equal(
    store.markDirty((e) => e.key === "file:fs:y.txt"),
    1,
  );
  assert.equal(entryY.validator.revalidateFile, true);
  assert.equal(entryY.validator.rerenderRequired, true);

  // B8: standalone create().adopt() also calls MetabrowserPageLabels.surfaceActivated(host)
  const adoptHost = new FakeElement("div");
  store.adopt({
    host: adoptHost,
    key: "file:fs:adopted.txt",
    tab: "files",
    kind: "text",
  });
  assert.ok(pageLabelEvents.includes("file:fs:adopted.txt"));

  return { ok: true };
}

function testBfcacheSingleSuspendAncestorDirtyAndWeightCache() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const store = SurfaceStore.create({ pane, previewPane });

  // B7a: handlePageHide(true) + suspendActive() calls lifecycle.suspend() only ONCE
  const c1 = previewPane.claim("file", { folder: false, path: "guide.md" });
  const s1 = store.stage({ key: "file:fs:guide.md", tab: "files", kind: "markdown", claim: c1 });
  let suspendCount = 0;
  let resumeCount = 0;
  const e1 = store.commit(s1, {
    validator: {
      dependentPaths: new Set(["docs/images/hero.png"]),
    },
    paneAttrs: { renderedPath: "guide.md" },
    lifecycle: {
      suspend: () => {
        suspendCount += 1;
      },
      resume: () => {
        resumeCount += 1;
      },
    },
  });
  store.handlePageHide(true);
  assert.equal(suspendCount, 1);
  assert.equal(e1.lifecycleSuspended, true);
  store.suspendActive("tab-switch");
  assert.equal(suspendCount, 1, "pagehide + suspendActive must NOT double-suspend");

  // Subsequent resume() clears lifecycleSuspended so future suspend invokes suspend() again
  const c1Resume = previewPane.claim("file", { folder: false, path: "guide.md" });
  store.resume("file:fs:guide.md", { claim: c1Resume });
  assert.equal(resumeCount, 1);
  assert.equal(e1.lifecycleSuspended, false);
  store.suspendActive("second-leave");
  assert.equal(suspendCount, 2);

  // B7b: markFilesDirty checks ancestor directories for dependentPaths without false prefix match
  e1.validator.revalidateFile = false;
  e1.validator.rerenderRequired = false;
  // Sibling prefix must NOT match
  assert.equal(store.markFilesDirty(["docs/img"]), 0);
  assert.equal(e1.validator.rerenderRequired, false);
  // Ancestor directory DOES match
  assert.equal(store.markFilesDirty(["docs/images"]), 1);
  assert.equal(e1.validator.revalidateFile, true);
  assert.equal(e1.validator.rerenderRequired, true);
  // Top-level ancestor with trailing slash matches
  e1.validator.revalidateFile = false;
  e1.validator.rerenderRequired = false;
  assert.equal(store.markFilesDirty(["docs/"]), 1);
  assert.equal(e1.validator.rerenderRequired, true);
  // Root path "" matches
  e1.validator.revalidateFile = false;
  e1.validator.rerenderRequired = false;
  assert.equal(store.markFilesDirty([""]), 1);
  assert.equal(e1.validator.rerenderRequired, true);

  // C1: suspendEntry() unconditionally refreshes composite weight so unannounced async
  // DOM growth and canvas teardown are always measured before caps and enforceBudgets().
  const cStatic = previewPane.claim("file", { folder: false, path: "static.txt" });
  const sStatic = store.stage({
    key: "file:fs:static.txt",
    tab: "files",
    kind: "text",
    claim: cStatic,
  });
  populateDomNodes(sStatic.host, 12);
  const tagCallsStatic = [];
  const origGetByTagStatic = sStatic.host.getElementsByTagName.bind(sStatic.host);
  sStatic.host.getElementsByTagName = (tag) => {
    tagCallsStatic.push(tag);
    return origGetByTagStatic(tag);
  };
  const eStatic = store.commit(sStatic, {});
  assert.equal(eStatic.weight.domNodes, 12);
  // Mutate DOM without calling updateEntryMeta(), then suspend.
  populateDomNodes(sStatic.host, 5);
  tagCallsStatic.length = 0;

  store.suspendActive("leave-static");
  assert.ok(tagCallsStatic.includes("*"), "suspendEntry unconditionally measures full DOM weight");
  assert.equal(eStatic.weight.domNodes, 17);

  // Canvas surface still refreshes backing bytes and catches zeroCanvas() on suspend.
  const cCanvas = previewPane.claim("file", { folder: true, path: "tree" });
  const sCanvas = store.stage({
    key: "file:fs:tree",
    tab: "files",
    kind: "folder",
    claim: cCanvas,
  });
  const canvas = new FakeElement("canvas");
  canvas.width = 50;
  canvas.height = 50;
  sCanvas.host.appendChild(canvas);
  const tagCallsCanvas = [];
  const origGetByTagCanvas = sCanvas.host.getElementsByTagName.bind(sCanvas.host);
  sCanvas.host.getElementsByTagName = (tag) => {
    tagCallsCanvas.push(tag);
    return origGetByTagCanvas(tag);
  };
  const eCanvas = store.commit(sCanvas, {
    lifecycle: {
      suspend: () => {
        canvas.width = 0;
        canvas.height = 0;
      },
    },
  });
  assert.equal(eCanvas.weight.backingBytes, 50 * 50 * 4);
  tagCallsCanvas.length = 0;
  store.suspendActive("leave-canvas");
  assert.ok(tagCallsCanvas.includes("canvas"), "canvas surface scans canvas backing on suspend");
  assert.equal(eCanvas.weight.backingBytes, 0);

  return { ok: true };
}

function testCompositeWeightTrimInSuspendAndBudgets() {
  const { pane, SurfaceStore, NavigationRoute } = createHarness();
  const previewPane = NavigationRoute.createPreviewPaneLifecycle();
  const disposedKeys = [];

  const store = SurfaceStore.create({
    pane,
    previewPane,
    budgets: {
      maxConnectedSurfaces: 2,
      maxConnectedDomNodes: 80,
      maxRetainedSurfaces: 6,
      maxRetainedDomNodes: 120,
      maxRetainedRawBytes: 2000,
      maxRetainedBackingBytes: 10_000,
      maxSingleSurfaceDomNodes: 60,
      maxSingleSurfaceRawBytes: 1000,
    },
  });

  // 1) suspendEntry() trims an oversized single surface before disposing it.
  // Pull request 7 has 20 lightweight header/conversation nodes + 50 heavy files-tab nodes = 70 (> 60).
  const cPullA = previewPane.claim("pull-request");
  const sPullA = store.stage({ key: "pull:7", tab: "pulls", kind: "pull-request", claim: cPullA });
  const conv7 = new FakeElement("div");
  populateDomNodes(conv7, 19);
  const diff7 = new FakeElement("div");
  populateDomNodes(diff7, 49);
  sPullA.host.appendChild(conv7);
  sPullA.host.appendChild(diff7);
  let pullATrimCalls = 0;
  const entryPullA = store.commit(sPullA, {
    lifecycle: {
      trim: () => {
        pullATrimCalls += 1;
        if (diff7.parentElement) {
          diff7.remove();
          return true;
        }
        return false;
      },
      dispose: () => disposedKeys.push("pull:7"),
    },
  });
  assert.equal(entryPullA.weight.domNodes, 70);
  store.suspendActive("leave-pull-a");
  // trim() dropped DOM nodes from 70 -> 20 (<= maxSingleSurfaceDomNodes=60), saving pull:7.
  assert.equal(pullATrimCalls, 1);
  assert.equal(store.acquire("pull:7"), entryPullA);
  assert.equal(entryPullA.weight.domNodes, 20);
  assert.equal(entryPullA.tier, "detached");
  assert.equal(disposedKeys.includes("pull:7"), false);
  assertInvariants(pane, store);

  // 2) Buggy trim() that always returns true without reducing weight is bounded to <= 8 calls
  //    and still disposes the oversized surface.
  const cBuggy = previewPane.claim("pull-request");
  const sBuggy = store.stage({
    key: "pull:99",
    tab: "pulls",
    kind: "pull-request",
    claim: cBuggy,
  });
  populateDomNodes(sBuggy.host, 75);
  let buggyTrimCalls = 0;
  store.commit(sBuggy, {
    lifecycle: {
      trim: () => {
        buggyTrimCalls += 1;
        return true;
      },
      dispose: () => disposedKeys.push("pull:99"),
    },
  });
  store.suspendActive("leave-buggy");
  assert.equal(buggyTrimCalls, 8, "bounded trim loop must cap at 8 iterations");
  assert.equal(store.acquire("pull:99"), null);
  assert.ok(disposedKeys.includes("pull:99"));
  assertInvariants(pane, store);

  // 3) enforceBudgets() Step 2 trims suspended pull/stack surfaces before disposing them
  //    when total retained DOM nodes exceed maxRetainedDomNodes (120).
  const cPullB = previewPane.claim("pull-request");
  const sPullB = store.stage({ key: "pull:8", tab: "pulls", kind: "pull-request", claim: cPullB });
  const conv8 = new FakeElement("div");
  populateDomNodes(conv8, 9); // 10 nodes
  const diff8 = new FakeElement("div");
  populateDomNodes(diff8, 44); // 45 nodes -> total 55 (<= single cap 60)
  sPullB.host.appendChild(conv8);
  sPullB.host.appendChild(diff8);
  let pullBTrimCalls = 0;
  const entryPullB = store.commit(sPullB, {
    lifecycle: {
      trim: () => {
        pullBTrimCalls += 1;
        if (diff8.parentElement) {
          diff8.remove();
          return true;
        }
        return false;
      },
      dispose: () => disposedKeys.push("pull:8"),
    },
  });
  assert.equal(entryPullB.weight.domNodes, 55);
  // Suspend pull:8 cleanly (under single cap 60; total = 20 + 55 = 75 <= 120)
  store.suspendActive("leave-pull-b");
  assert.equal(pullBTrimCalls, 0);
  assert.equal(store.acquire("pull:8"), entryPullB);

  // Commit a heavy active file (55 nodes): total = 20 (pull:7) + 55 (pull:8) + 55 (file) = 130 > 120!
  // Step 2b trims pull:8 (55 -> 10), bringing total to 20 + 10 + 55 = 85 <= 120 so all 3 survive.
  const cFile = previewPane.claim("file", { folder: false, path: "big.py" });
  const sFile = store.stage({ key: "file::big.py", tab: "files", kind: "text", claim: cFile });
  populateDomNodes(sFile.host, 55);
  store.commit(sFile, {});
  assert.equal(pullBTrimCalls, 1, "enforceBudgets must trim suspended pull before evicting");
  assert.equal(entryPullB.weight.domNodes, 10);
  assert.equal(store.acquire("pull:7"), entryPullA, "pull:7 kept retained");
  assert.equal(store.acquire("pull:8"), entryPullB, "pull:8 kept retained after diff trim");
  assert.equal(disposedKeys.includes("pull:8"), false);
  assert.equal(store.stats().totalDomNodes, 85);
  assertInvariants(pane, store);

  return { ok: true, pullATrimCalls, pullBTrimCalls, buggyTrimCalls };
}

function testTrimThrowSafetyReentrancyAndUnannouncedGrowth() {
  // B1a: trim() throwing after removing DOM nodes still refreshes weight & updates
  // Step 2b totals so Step 2c does NOT evict a healthy neighbor entry.
  {
    const { pane, SurfaceStore, NavigationRoute } = createHarness();
    const previewPane = NavigationRoute.createPreviewPaneLifecycle();
    const disposeErrors = [];
    const disposedKeys = [];
    const store = SurfaceStore.create({
      pane,
      previewPane,
      onDisposeError: (err) => disposeErrors.push(String(err)),
      budgets: {
        maxConnectedSurfaces: 4,
        maxConnectedDomNodes: 200,
        maxRetainedSurfaces: 6,
        maxRetainedDomNodes: 100,
        maxRetainedRawBytes: 10_000,
        maxRetainedBackingBytes: 10_000,
        maxSingleSurfaceDomNodes: 80,
        maxSingleSurfaceRawBytes: 5000,
      },
    });

    const cThrow = previewPane.claim("pull-request");
    const sThrow = store.stage({
      key: "pull:10",
      tab: "pulls",
      kind: "pull-request",
      claim: cThrow,
    });
    const header10 = new FakeElement("div");
    populateDomNodes(header10, 14); // 15 nodes
    const diff10 = new FakeElement("div");
    populateDomNodes(diff10, 44); // 45 nodes -> total 60
    sThrow.host.appendChild(header10);
    sThrow.host.appendChild(diff10);
    const entryThrow = store.commit(sThrow, {
      lifecycle: {
        trim: () => {
          if (diff10.parentElement) {
            diff10.remove();
          }
          throw new Error("trim failed after removing diff");
        },
        dispose: () => disposedKeys.push("pull:10"),
      },
    });
    assert.equal(entryThrow.weight.domNodes, 60);
    store.suspendActive("leave-pull-10");

    // Healthy neighbor surface (30 nodes)
    const cNeighbor = previewPane.claim("file", { folder: false, path: "neighbor.py" });
    const sNeighbor = store.stage({
      key: "file::neighbor.py",
      tab: "files",
      kind: "text",
      claim: cNeighbor,
    });
    populateDomNodes(sNeighbor.host, 30);
    const entryNeighbor = store.commit(sNeighbor, {
      lifecycle: { dispose: () => disposedKeys.push("file::neighbor.py") },
    });
    store.suspendActive("leave-neighbor");

    // Incoming active surface (50 nodes): 60 + 30 + 50 = 140 > 100.
    // pull:10's trim removes 45 nodes (60 -> 15) and throws; updated total is 15 + 30 + 50 = 95 <= 100.
    const cIncoming = previewPane.claim("file", { folder: false, path: "incoming.py" });
    const sIncoming = store.stage({
      key: "file::incoming.py",
      tab: "files",
      kind: "text",
      claim: cIncoming,
    });
    populateDomNodes(sIncoming.host, 50);
    store.commit(sIncoming, {});

    assert.equal(disposeErrors.length, 1);
    assert.equal(entryThrow.weight.domNodes, 15, "weight refreshed despite trim() throw");
    assert.equal(store.acquire("pull:10"), entryThrow, "trimmed entry kept after partial trim");
    assert.equal(
      store.acquire("file::neighbor.py"),
      entryNeighbor,
      "healthy neighbor must NOT be evicted when throwing trim() reduced weight under budget",
    );
    assert.deepEqual(disposedKeys, []);
    assert.equal(store.stats().totalDomNodes, 95);
    assertInvariants(pane, store);
  }

  // B1b: Re-entrant enforceBudgets() (e.g. triggered during a dispose hook) runs a
  // follow-up pass instead of being silently dropped.
  {
    const { pane, SurfaceStore, NavigationRoute } = createHarness();
    const previewPane = NavigationRoute.createPreviewPaneLifecycle();
    const disposedKeys = [];
    /** @type {ReturnType<typeof SurfaceStore.create>} */
    let store;
    store = SurfaceStore.create({
      pane,
      previewPane,
      budgets: {
        maxConnectedSurfaces: 4,
        maxConnectedDomNodes: 500,
        maxRetainedSurfaces: 3,
        maxRetainedDomNodes: 1000,
        maxRetainedRawBytes: 10_000,
        maxRetainedBackingBytes: 10_000,
        maxSingleSurfaceDomNodes: 500,
        maxSingleSurfaceRawBytes: 5000,
      },
    });

    function mountSimple(key, extraDispose) {
      const claim = previewPane.claim("file", { folder: false, path: key });
      const st = store.stage({ key, tab: "files", kind: "text", claim });
      populateDomNodes(st.host, 5);
      return store.commit(st, {
        lifecycle: {
          dispose: () => {
            disposedKeys.push(key);
            extraDispose?.();
          },
        },
      });
    }

    mountSimple("file::s1", () => {
      // Re-entrant budget tightening while enforceBudgets() is already active!
      store.reconfigure({ budgets: { maxRetainedSurfaces: 2 } });
    });
    mountSimple("file::s2");
    mountSimple("file::s3");
    assert.equal(store.stats().totalSurfaces, 3);

    // Committing s4 evicts s1 (4 -> 3), whose dispose lowers maxRetainedSurfaces to 2.
    // The follow-up pass MUST immediately evict s2 so totalSurfaces drops to 2.
    mountSimple("file::s4");
    assert.deepEqual(disposedKeys, ["file::s1", "file::s2"]);
    assert.equal(store.stats().totalSurfaces, 2);
    assert.equal(store.acquire("file::s1"), null);
    assert.equal(store.acquire("file::s2"), null);
    assert.ok(store.acquire("file::s3"));
    assert.ok(store.acquire("file::s4"));
    assertInvariants(pane, store);
  }

  // C1: Unannounced async DOM growth (without updateEntryMeta) is measured on
  // suspendActive() and triggers trim() cleanly (or disposes when untrimmable).
  {
    const { pane, SurfaceStore, NavigationRoute } = createHarness();
    const previewPane = NavigationRoute.createPreviewPaneLifecycle();
    const disposedKeys = [];
    const store = SurfaceStore.create({
      pane,
      previewPane,
      budgets: {
        maxConnectedSurfaces: 4,
        maxConnectedDomNodes: 200,
        maxRetainedSurfaces: 6,
        maxRetainedDomNodes: 200,
        maxRetainedRawBytes: 10_000,
        maxRetainedBackingBytes: 10_000,
        maxSingleSurfaceDomNodes: 40,
        maxSingleSurfaceRawBytes: 5000,
      },
    });

    const cHydrate = previewPane.claim("pull-request");
    const sHydrate = store.stage({
      key: "pull:20",
      tab: "pulls",
      kind: "pull-request",
      claim: cHydrate,
    });
    populateDomNodes(sHydrate.host, 10);
    const asyncDiff = new FakeElement("div");
    populateDomNodes(asyncDiff, 49); // 50 nodes once attached
    let trimCalls = 0;
    const entryHydrate = store.commit(sHydrate, {
      lifecycle: {
        trim: () => {
          trimCalls += 1;
          if (asyncDiff.parentElement) {
            asyncDiff.remove();
            return true;
          }
          return false;
        },
        dispose: () => disposedKeys.push("pull:20"),
      },
    });
    assert.equal(entryHydrate.weight.domNodes, 10);

    // Simulate async sub-tab hydration mutating DOM without calling updateEntryMeta().
    sHydrate.host.appendChild(asyncDiff);
    assert.equal(entryHydrate.weight.domNodes, 10, "stale weight before suspend");

    store.suspendActive("leave-hydrated");
    assert.equal(trimCalls, 1, "unannounced DOM growth must trigger trim() on suspend");
    assert.equal(store.acquire("pull:20"), entryHydrate, "trimmed entry retained");
    assert.equal(entryHydrate.weight.domNodes, 10);
    assert.deepEqual(disposedKeys, []);

    // Untrimmable unannounced DOM growth exceeding single-surface cap disposes cleanly.
    const cNoTrim = previewPane.claim("file", { folder: false, path: "async-grow.txt" });
    const sNoTrim = store.stage({
      key: "file::async-grow.txt",
      tab: "files",
      kind: "text",
      claim: cNoTrim,
    });
    populateDomNodes(sNoTrim.host, 5);
    store.commit(sNoTrim, {
      lifecycle: { dispose: () => disposedKeys.push("file::async-grow.txt") },
    });
    populateDomNodes(sNoTrim.host, 50); // total 55 > 40, no updateEntryMeta
    store.suspendActive("leave-untrimmable");
    assert.equal(store.acquire("file::async-grow.txt"), null);
    assert.deepEqual(disposedKeys, ["file::async-grow.txt"]);
    assertInvariants(pane, store);
  }

  return { ok: true };
}

function main() {
  const report = {
    helpersAndWeight: testHelpersAndWeight(),
    claimBoundTransitions: testClaimBoundTransitionsAndPaneAttrs(),
    singleDisposalAndReentrancy: testSingleDisposalAndReentrancy(),
    twoTierBudgets: testTwoTierBudgetsPinsAndTreemapZeroCanvas(),
    markDirtyDependentPaths: testMarkDirtyDependentPaths(),
    coldBootAndBfcache: testColdBootAutoAdoptAndBfcache(),
    resumeSameEntryAndThrowRecovery: testResumeSameEntryAndThrowRecovery(),
    mountUnmanagedAndEvictFile: testMountUnmanagedClearsAllMirroredAttrsAndEvictFile(),
    resumeScrollOrdering: testResumeScrollOrderingAndSyncOnce(),
    allowlistStageAndMeta: testRetainableAllowlistStageCurrentAndUpdateMeta(),
    bfcacheAncestorAndWeightCache: testBfcacheSingleSuspendAncestorDirtyAndWeightCache(),
    compositeWeightTrim: testCompositeWeightTrimInSuspendAndBudgets(),
    trimThrowReentrancyAndUnannouncedGrowth: testTrimThrowSafetyReentrancyAndUnannouncedGrowth(),
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
}

main();
