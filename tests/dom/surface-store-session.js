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

  const { sandbox, pane, SurfaceStore, NavigationRoute } = createHarness({ pendingSurface });
  // Global slot was auto-adopted and cleared on script load!
  assert.equal(sandbox.__metabrowserPendingSurface, null);

  const shellStore = SurfaceStore.shell();
  assert.equal(shellStore.active()?.key, "file:fs:README.md");
  assert.equal(pane.dataset.renderedPath, "README.md");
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

function main() {
  const report = {
    helpersAndWeight: testHelpersAndWeight(),
    claimBoundTransitions: testClaimBoundTransitionsAndPaneAttrs(),
    singleDisposalAndReentrancy: testSingleDisposalAndReentrancy(),
    twoTierBudgets: testTwoTierBudgetsPinsAndTreemapZeroCanvas(),
    markDirtyDependentPaths: testMarkDirtyDependentPaths(),
    coldBootAndBfcache: testColdBootAutoAdoptAndBfcache(),
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
}

main();
