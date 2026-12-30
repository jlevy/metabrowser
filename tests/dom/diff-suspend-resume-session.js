// Browserless invariant checks for reversible suspend() / resume() across the diff plugin:
// createHydrationScheduler, mountDiffView, diff-summary.js, diff-markdown.js,
// diff-type-filter.js, and mountTypeFiltered in diff/index.js.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const changedFilesTree = require("./changed-files-tree-fixture.js").changedFilesTree();
const painters = require("./changed-files-tree-fixture.js").shellPainters();

// Load real static/filter-controls.js so both mountDiffView and mountTypeFiltered render real chips/menus.
const fcSandbox = {
  console: { warn() {}, error() {} },
  JSON,
  String,
  Array,
  Object,
  MetabrowserIcons: {
    toggle: "",
    withClass: (name, cls) => `<i class="${cls}" data-icon="${name}"></i>`,
  },
  MetabrowserFileTypes: { iconFor: () => null },
  MetabrowserFileTypeTaxonomy: {
    displayGroups: [
      { id: "documentation", label: "Documentation", icon: "doc" },
      { id: "code", label: "Code", icon: "code" },
    ],
    families: [
      { id: "markdown", label: "Markdown", groupId: "documentation", extensions: [".md"] },
      { id: "python", label: "Python", groupId: "code", extensions: [".py"] },
      { id: "javascript", label: "JavaScript", groupId: "code", extensions: [".js"] },
    ],
  },
  METABROWSER_SETTINGS: {
    FILTER_TYPE_PRESETS: [
      { id: "docs", label: "Documentation", values: [".md", "readme"] },
      { id: "code", label: "Code", values: [".py", ".js"] },
    ],
  },
  metabrowser: {},
};
fcSandbox.window = fcSandbox;
fcSandbox.globalThis = fcSandbox;
vm.createContext(fcSandbox);
vm.runInContext(
  fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/filter-controls.js"), "utf-8"),
  fcSandbox,
  { filename: "filter-controls.js" },
);
const realFilterControls = fcSandbox.metabrowser.filterControls;
Object.assign(globalThis, {
  MetabrowserFileTypeTaxonomy: fcSandbox.MetabrowserFileTypeTaxonomy,
  METABROWSER_SETTINGS: fcSandbox.METABROWSER_SETTINGS,
});

// ── Tracked DOM / Observer / Event / Shortcut harness ────────────────────────

class TrackedEventTarget {
  constructor() {
    /** @type {Map<string, Set<{handler: Function, capture: boolean}>>} */
    this._listeners = new Map();
  }

  addEventListener(type, handler, options) {
    const capture = typeof options === "boolean" ? options : Boolean(options?.capture);
    const signal = typeof options === "object" && options !== null ? options.signal : undefined;
    if (signal?.aborted) {
      return;
    }
    const set = this._listeners.get(type) ?? new Set();
    const record = { handler, capture };
    set.add(record);
    this._listeners.set(type, set);
    if (signal) {
      signal.addEventListener("abort", () => set.delete(record), { once: true });
    }
  }

  removeEventListener(type, handler, options) {
    const capture = typeof options === "boolean" ? options : Boolean(options?.capture);
    const set = this._listeners.get(type);
    if (!set) {
      return;
    }
    for (const record of set) {
      if (record.handler === handler && record.capture === capture) {
        set.delete(record);
      }
    }
  }

  listenerCount(type) {
    return this._listeners.get(type)?.size ?? 0;
  }

  dispatchLocal(type, event = {}) {
    for (const record of [...(this._listeners.get(type) ?? [])]) {
      record.handler({ target: this, ...event });
    }
  }
}

class FakeClassList {
  constructor(owner) {
    this.owner = owner;
  }

  _set() {
    return new Set(this.owner._className.split(" ").filter(Boolean));
  }

  _write(set) {
    this.owner._className = [...set].join(" ");
  }

  add(...names) {
    const set = this._set();
    for (const name of names) {
      set.add(name);
    }
    this._write(set);
  }

  remove(...names) {
    const set = this._set();
    for (const name of names) {
      set.delete(name);
    }
    this._write(set);
  }

  toggle(name, force) {
    const set = this._set();
    const want = force === undefined ? !set.has(name) : force;
    if (want) {
      set.add(name);
    } else {
      set.delete(name);
    }
    this._write(set);
    return want;
  }

  contains(name) {
    return this._set().has(name);
  }
}

class FakeNode extends TrackedEventTarget {
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase();
    this._className = "";
    this._innerHTML = "";
    this.textContent = "";
    this.dataset = {};
    this.children = [];
    this.parentNode = null;
    this.attributes = new Map();
    this.hidden = false;
    this.inert = false;
    this.scrollTop = 0;
    this.clientHeight = 800;
    this.contentWidth = 1000;
    this.ownerDocument = null;
    this.classList = new FakeClassList(this);
    this.style = {
      _props: new Map(),
      height: "",
      top: "",
      setProperty(k, v) {
        this._props.set(k, String(v));
      },
      getPropertyValue(k) {
        return this._props.get(k) ?? "";
      },
      removeProperty(k) {
        this._props.delete(k);
      },
    };
  }

  get className() {
    return this._className;
  }

  set className(value) {
    this._className = String(value);
  }

  get id() {
    return this.attributes.get("id") ?? "";
  }

  set id(value) {
    this.attributes.set("id", String(value));
  }

  get parentElement() {
    return this.parentNode;
  }

  get isConnected() {
    for (let node = this; node; node = node.parentNode) {
      if (node === fakeDoc.body || node === fakeDoc) {
        return true;
      }
    }
    return false;
  }

  get firstElementChild() {
    return this.children[0] ?? null;
  }

  get nextElementSibling() {
    const siblings = this.parentNode?.children ?? [];
    return siblings[siblings.indexOf(this) + 1] ?? null;
  }

  get previousElementSibling() {
    const siblings = this.parentNode?.children ?? [];
    return siblings[siblings.indexOf(this) - 1] ?? null;
  }

  get offsetHeight() {
    return 120;
  }

  get innerHTML() {
    return this._innerHTML;
  }

  set innerHTML(value) {
    this._innerHTML = String(value);
    this.children = [];
    // Parse chip buttons and chip-menu toggle so querySelector/attachKey/retarget work cleanly.
    const chipRe = /data-chip-value="([^"]+)"/g;
    for (const match of this._innerHTML.matchAll(chipRe)) {
      const chip = new FakeNode("button");
      chip.ownerDocument = this.ownerDocument;
      chip.setAttribute("data-chip-value", match[1]);
      chip.dataset.chipValue = match[1];
      chip.parentNode = this;
      this.children.push(chip);
    }
    if (this._innerHTML.includes("data-chip-menu-toggle")) {
      const toggle = new FakeNode("button");
      toggle.ownerDocument = this.ownerDocument;
      toggle.setAttribute("data-chip-menu-toggle", "");
      toggle.parentNode = this;
      this.children.push(toggle);
    }
  }

  append(...nodes) {
    for (const raw of nodes) {
      if (typeof raw === "string") {
        this.textContent += raw;
        continue;
      }
      if (raw.tagName === "#FRAGMENT") {
        this.append(...raw.children);
        raw.children = [];
        continue;
      }
      if (raw.parentNode) {
        raw.remove();
      }
      raw.parentNode = this;
      raw.ownerDocument = this.ownerDocument ?? fakeDoc;
      this.children.push(raw);
    }
  }

  before(...nodes) {
    if (!this.parentNode) {
      return;
    }
    const index = this.parentNode.children.indexOf(this);
    const expanded = [];
    for (const raw of nodes) {
      if (raw.parentNode) {
        raw.remove();
      }
      raw.parentNode = this.parentNode;
      raw.ownerDocument = this.ownerDocument ?? fakeDoc;
      expanded.push(raw);
    }
    this.parentNode.children.splice(index, 0, ...expanded);
  }

  after(...nodes) {
    if (!this.parentNode) {
      return;
    }
    const index = this.parentNode.children.indexOf(this);
    const expanded = [];
    for (const raw of nodes) {
      if (raw.parentNode) {
        raw.remove();
      }
      raw.parentNode = this.parentNode;
      raw.ownerDocument = this.ownerDocument ?? fakeDoc;
      expanded.push(raw);
    }
    this.parentNode.children.splice(index + 1, 0, ...expanded);
  }

  insertBefore(node, ref) {
    if (node.parentNode) {
      node.remove();
    }
    node.parentNode = this;
    node.ownerDocument = this.ownerDocument ?? fakeDoc;
    if (ref === null || ref === undefined) {
      this.children.push(node);
      return node;
    }
    const idx = this.children.indexOf(ref);
    if (idx === -1) {
      this.children.push(node);
    } else {
      this.children.splice(idx, 0, node);
    }
    return node;
  }

  replaceChildren(...nodes) {
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    this.textContent = "";
    this.append(...nodes);
  }

  replaceWith(...nodes) {
    if (!this.parentNode) {
      return;
    }
    const idx = this.parentNode.children.indexOf(this);
    this.parentNode.children.splice(idx, 1, ...nodes);
    for (const node of nodes) {
      node.parentNode = this.parentNode;
      node.ownerDocument = this.ownerDocument ?? fakeDoc;
    }
    this.parentNode = null;
  }

  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
      this.parentNode = null;
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  hasAttribute(name) {
    return this.attributes.has(name);
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  contains(other) {
    for (let node = other; node; node = node.parentNode) {
      if (node === this) {
        return true;
      }
    }
    return false;
  }

  matches(selector) {
    if (selector.startsWith(".")) {
      return this.classList.contains(selector.slice(1));
    }
    const attrEq = /^\[([^=\]]+)="([^"]+)"\]$/.exec(selector);
    if (attrEq) {
      return this.getAttribute(attrEq[1]) === attrEq[2];
    }
    const attrOnly = /^\[([^=\]]+)\]$/.exec(selector);
    if (attrOnly) {
      return this.hasAttribute(attrOnly[1]);
    }
    const tagAttr = /^([a-z]+)\[([^=\]]+)(?:="([^"]*)")?\]$/i.exec(selector);
    if (tagAttr) {
      if (this.tagName !== tagAttr[1].toUpperCase()) {
        return false;
      }
      return tagAttr[3] !== undefined
        ? this.getAttribute(tagAttr[2]) === tagAttr[3]
        : this.hasAttribute(tagAttr[2]);
    }
    if (selector === 'a[href^="/view/"]') {
      return this.tagName === "A" && (this.getAttribute("href") ?? "").startsWith("/view/");
    }
    return false;
  }

  closest(selector) {
    for (let node = this; node; node = node.parentNode) {
      if (typeof node.matches === "function" && node.matches(selector)) {
        return node;
      }
    }
    return null;
  }

  *walk() {
    yield this;
    for (const child of this.children) {
      yield* child.walk();
    }
  }

  querySelector(selector) {
    for (const node of this.walk()) {
      if (node !== this && node.matches(selector)) {
        return node;
      }
    }
    return null;
  }

  querySelectorAll(selector) {
    const out = [];
    for (const node of this.walk()) {
      if (node !== this && node.matches(selector)) {
        out.push(node);
      }
    }
    return out;
  }

  focus() {}
  scrollIntoView() {}

  getBoundingClientRect() {
    // Inherit width from nearest ancestor container that sets contentWidth.
    let width = this.contentWidth;
    for (let node = this; node; node = node.parentNode) {
      if (node._explicitWidth !== undefined) {
        width = node._explicitWidth;
        break;
      }
    }
    return { top: 0, bottom: 200, left: 0, right: width, width, height: 200 };
  }
}

class FakeDocument extends TrackedEventTarget {
  constructor() {
    super();
    this.body = new FakeNode("body");
    this.body.ownerDocument = this;
    this.scrollingElement = this.body;
    this.activeElement = null;
    this.baseURI = "http://127.0.0.1:8123/";
    this.defaultView = null;
  }

  createElement(tag) {
    const el = new FakeNode(tag);
    el.ownerDocument = this;
    return el;
  }

  createDocumentFragment() {
    const frag = new FakeNode("#FRAGMENT");
    frag.ownerDocument = this;
    return frag;
  }
}

const fakeDoc = new FakeDocument();
const fakeWindow = new TrackedEventTarget();
fakeDoc.defaultView = fakeWindow;
let nextRafId = 1;
const rafCallbacks = new Map();
fakeWindow.requestAnimationFrame = (cb) => {
  const id = nextRafId++;
  rafCallbacks.set(id, cb);
  return id;
};
fakeWindow.cancelAnimationFrame = (id) => {
  rafCallbacks.delete(id);
};
fakeWindow.innerHeight = 900;

function flushRafs() {
  const pending = [...rafCallbacks.entries()];
  rafCallbacks.clear();
  for (const [, cb] of pending) {
    cb();
  }
}

const resizeObservers = [];
class TrackedResizeObserver {
  constructor(callback) {
    this.callback = callback;
    this.targets = new Set();
    resizeObservers.push(this);
  }
  observe(target) {
    this.targets.add(target);
  }
  unobserve(target) {
    this.targets.delete(target);
  }
  disconnect() {
    this.targets.clear();
  }
}

const intersectionObservers = [];
class TrackedIntersectionObserver {
  constructor(callback, options = {}) {
    this.callback = callback;
    this.options = options;
    this.targets = new Set();
    intersectionObservers.push(this);
  }
  observe(target) {
    this.targets.add(target);
  }
  unobserve(target) {
    this.targets.delete(target);
  }
  disconnect() {
    this.targets.clear();
  }
}

function activeResizeTargets() {
  return resizeObservers.reduce((sum, obs) => sum + obs.targets.size, 0);
}

function activeIntersectionTargets() {
  return intersectionObservers.reduce((sum, obs) => sum + obs.targets.size, 0);
}

globalThis.Node = FakeNode;
globalThis.Element = FakeNode;
globalThis.document = fakeDoc;
globalThis.window = fakeWindow;
globalThis.requestAnimationFrame = fakeWindow.requestAnimationFrame;
globalThis.cancelAnimationFrame = fakeWindow.cancelAnimationFrame;
globalThis.ResizeObserver = TrackedResizeObserver;
globalThis.IntersectionObserver = TrackedIntersectionObserver;
globalThis.getComputedStyle = () => ({
  fontSize: "14px",
  overflowY: "visible",
  getPropertyValue: (name) => (name === "--ui-row-height" ? "24px" : ""),
});

/** Shortcut tracker matching the SDK's shortcuts.attach() contract. */
function createShortcutTracker() {
  /** @type {Map<string, {id: string, key: string, element: unknown, detached: boolean}>} */
  const active = new Map();
  return {
    active,
    activeIds: () => [...active.keys()].sort(),
    api: {
      attach(element, options) {
        assert.equal(active.has(options.id), false, `duplicate shortcut attach for ${options.id}`);
        const rec = { id: options.id, key: options.key, element, detached: false };
        active.set(options.id, rec);
        return {
          retarget(next) {
            rec.element = next;
          },
          detach() {
            rec.detached = true;
            active.delete(options.id);
          },
        };
      },
    },
  };
}

function sampleDocument(withRevision = true) {
  const readyChange = {
    id: "f1",
    kind: "modified",
    old: { path: "src/app.py", mode: "100644", entry_type: "file", oid: "1".repeat(40) },
    new: { path: "src/app.py", mode: "100644", entry_type: "file", oid: "2".repeat(40) },
    similarity: null,
    binary: false,
    availability: "ready",
    additions: 1,
    deletions: 1,
  };
  const mdChange = {
    id: "f2",
    kind: "modified",
    old: { path: "docs/guide.md", mode: "100644", entry_type: "file", oid: "3".repeat(40) },
    new: { path: "docs/guide.md", mode: "100644", entry_type: "file", oid: "4".repeat(40) },
    similarity: null,
    binary: false,
    availability: "ready",
    additions: 1,
    deletions: 0,
  };
  const deferredChange = {
    id: "f3",
    kind: "modified",
    old: { path: "src/later.py", mode: "100644", entry_type: "file", oid: "5".repeat(40) },
    new: { path: "src/later.py", mode: "100644", entry_type: "file", oid: "6".repeat(40) },
    similarity: null,
    binary: false,
    availability: "deferred",
    additions: 3,
    deletions: 1,
  };
  const doc = {
    version: "file-diff-v1",
    resolved: {
      comparison_id: "cmp-1",
      source: { name: "git" },
      left: { kind: "commit", id: "a".repeat(40) },
      right: { kind: "commit", id: "b".repeat(40) },
      options: { context: 3 },
      warnings: [],
    },
    manifest: {
      files: [readyChange, mdChange, deferredChange],
      totals: { files: 3, additions: 5, deletions: 2, exact: true },
      truncated: false,
    },
    patches: {
      f1: {
        truncated: false,
        hunks: [
          {
            old_start: 1,
            old_count: 2,
            new_start: 1,
            new_count: 2,
            heading: "",
            lines: [
              { op: "context", old_number: 1, new_number: 1, text: "x = 1", no_newline: false },
              { op: "del", old_number: 2, new_number: null, text: "y = 2", no_newline: false },
              { op: "add", old_number: null, new_number: 2, text: "y = 3", no_newline: false },
            ],
          },
        ],
      },
      f2: {
        truncated: false,
        hunks: [
          {
            old_start: 1,
            old_count: 1,
            new_start: 1,
            new_count: 2,
            heading: "",
            lines: [
              { op: "context", old_number: 1, new_number: 1, text: "# Guide", no_newline: false },
              { op: "add", old_number: null, new_number: 2, text: "Updated.", no_newline: false },
            ],
          },
        ],
      },
    },
  };
  if (withRevision) {
    Object.defineProperty(doc, "__revision", { value: "a..b", enumerable: false });
  }
  return doc;
}

const nextTick = () => new Promise((resolve) => setTimeout(resolve, 0));

const validCommitFixture = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/diff-view-file-responses.json"), "utf8"),
).commit.body;

function validComparisonPayload() {
  const doc = structuredClone(validCommitFixture);
  const last = doc.manifest.files.at(-1);
  if (last && last.availability === "ready") {
    last.availability = "deferred";
    delete doc.patches[last.id];
  }
  return doc;
}

async function testHydrationSchedulerPauseResume(diffView) {
  let time = 100;
  let frameSeq = 1;
  const frames = new Map();
  let timerSeq = 1;
  const timers = new Map();
  const abandoned = [];
  const loadSignals = [];
  const rendered = [];

  const scheduler = diffView.createHydrationScheduler({
    load(id, signal) {
      loadSignals.push({ id, signal });
      return new Promise((resolve, reject) => {
        signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), {
          once: true,
        });
        if (id === "f2") {
          queueMicrotask(() => {
            if (!signal.aborted) {
              resolve({ ok: true });
            }
          });
        }
      });
    },
    render(id) {
      rendered.push(id);
      return "painted";
    },
    fail(_id, err) {
      throw err;
    },
    abandon(id) {
      abandoned.push(id);
    },
    frame(cb) {
      const id = frameSeq++;
      frames.set(id, cb);
      return id;
    },
    cancelFrame(id) {
      frames.delete(id);
    },
    after(_ms, cb) {
      const id = timerSeq++;
      timers.set(id, cb);
      return id;
    },
    cancelAfter(id) {
      timers.delete(id);
    },
    now: () => time,
  });

  scheduler.add("f1", 1);
  scheduler.add("f2", 2);

  // Jump starts loading f1.
  const jumpPromise = scheduler.jump("f1");
  assert.equal(scheduler.snapshot().asking, "f1");

  // Pause aborts in-flight f1, supersedes jump, clears nearby, and is idempotent.
  scheduler.pause();
  scheduler.pause();
  assert.equal(await jumpPromise, "superseded");
  assert.equal(loadSignals[0].signal.aborted, true);
  assert.deepEqual(abandoned, ["f1"]);
  assert.equal(scheduler.snapshot().asking, null);
  assert.deepEqual(scheduler.snapshot().nearby, []);

  // Calls while paused are ignored.
  scheduler.setNearby([["f2", true]]);
  assert.equal(scheduler.jump("f2"), null);
  assert.equal(loadSignals.length, 1);

  // Resume restores scheduling and preserves entries (f2 loads and paints).
  time += 100;
  scheduler.resume();
  scheduler.resume();
  scheduler.setNearby([["f2", true]]);
  assert.equal(loadSignals.length, 2);
  assert.equal(loadSignals[1].id, "f2");
  await nextTick();
  for (const [, cb] of [...frames]) {
    frames.clear();
    cb();
  }
  assert.deepEqual(rendered, ["f2"]);
  scheduler.dispose();
}

async function testMountDiffViewSuspendResume(diffView, diffMarkdown) {
  resizeObservers.length = 0;
  intersectionObservers.length = 0;
  const shortcuts = createShortcutTracker();
  let layoutPref = "split";
  let pinChangedCallback = null;
  let viewFileCallbacks = null;
  let viewFileActionsCalls = 0;
  let closeHeadLinksObserved = 0;

  const pane = fakeDoc.createElement("div");
  pane.setAttribute("data-kpress-viewport", "");
  pane._explicitWidth = 1000;
  const container = fakeDoc.createElement("div");
  pane.append(container);
  fakeDoc.body.append(pane);

  const api = {
    ...painters,
    highlightSyntax: async () => null,
    isLargeTextPreview: () => true,
    langForPath: () => "",
    filterControls: {
      ...realFilterControls,
      bind: () => () => {},
      keepFocus: () => () => {},
    },
    shortcuts: shortcuts.api,
    prefs: {
      get(key, fallback) {
        return key === "diff.layout" ? layoutPref : fallback;
      },
      set() {
        return true;
      },
    },
  };

  // Spy on markdownViews.createMarkdownViews to verify closeHeadLinks deferral & observers.
  const wrappedMarkdownViews = {
    renderedFormat: diffMarkdown.renderedFormat,
    openHeadLinks: diffMarkdown.openHeadLinks,
    createMarkdownViews(deps) {
      const controller = diffMarkdown.createMarkdownViews(deps);
      return {
        ...controller,
        closeHeadLinks() {
          closeHeadLinksObserved += 1;
          controller.closeHeadLinks();
        },
      };
    },
  };

  const doc = sampleDocument();
  const handle = diffView.mountDiffView(container, doc, api, {
    changedFiles: changedFilesTree,
    markdownViews: wrappedMarkdownViews,
    renderMarkdown: async () => ({ status: "unavailable" }),
    onPinChanged(cb) {
      pinChangedCallback = cb;
      return () => {
        pinChangedCallback = null;
      };
    },
    viewFile(callbacks) {
      viewFileCallbacks = callbacks;
      return {
        actions() {
          viewFileActionsCalls += 1;
          return [
            {
              mode: "link",
              label: "View file",
              detail: "src/app.py",
              href: "/view/src/app.py",
            },
          ];
        },
        switching: () => false,
        switchTo: async () => ({ kind: "navigated" }),
        dispose() {},
      };
    },
  });

  const currentEvents = [];
  handle.onCurrentFile((file) => currentEvents.push(file?.fileId ?? null));
  assert.equal(currentEvents.length, 1);

  // Open the Diff summary tree so diff-summary.js mounts its scroll/resize/ResizeObserver hooks.
  const summaryToggle = container.querySelector(".diff-summary-toggle");
  assert.ok(summaryToggle, "multi-file diff renders a Diff summary toggle");
  summaryToggle.dispatchLocal("click");
  // Wait for dynamic import("./diff-summary.js") to mount the summary tree.
  for (let i = 0; i < 10 && fakeDoc.listenerCount("scroll") === 0; i += 1) {
    await nextTick();
  }
  assert.equal(fakeDoc.listenerCount("scroll"), 1, "summary tree attached document capture scroll");
  assert.equal(fakeWindow.listenerCount("resize"), 1, "summary tree attached window resize");

  const root = container.querySelector(".diff-root");
  assert.ok(root);
  const sectionsBefore = root.querySelectorAll(".diff-file");
  assert.ok(sectionsBefore.length >= 2);
  assert.equal(root.dataset.layout, "split");

  // Verify active hooks before suspend.
  assert.deepEqual(shortcuts.activeIds(), ["diff.layout", "diff.show"]);
  assert.equal(pane.listenerCount("scroll"), 1);
  assert.equal(fakeDoc.listenerCount("pointerup"), 1);
  assert.equal(fakeDoc.listenerCount("pointercancel"), 1);
  assert.equal(root.listenerCount("pointerdown"), 1);
  assert.equal(fakeWindow.listenerCount("beforeprint"), 1);
  assert.ok(activeResizeTargets() >= 2, "root and summary body are observed by ResizeObserver");
  assert.ok(
    activeIntersectionTargets() >= 2,
    "deferred file and markdown section are observed by IntersectionObserver",
  );

  const actionsBeforeSuspend = viewFileActionsCalls;

  // Idempotent suspend() tears down all observers, listeners, and shortcuts, preserving DOM.
  handle.suspend();
  handle.suspend();

  assert.equal(root.parentNode, container, "suspend never removes diff-root");
  const sectionsWhileSuspended = root.querySelectorAll(".diff-file");
  assert.equal(sectionsWhileSuspended.length, 3);
  for (let i = 0; i < sectionsBefore.length; i += 1) {
    assert.strictEqual(sectionsWhileSuspended[i], sectionsBefore[i]);
  }
  assert.deepEqual(shortcuts.activeIds(), [], "0 diff keys attached while suspended");
  assert.equal(activeResizeTargets(), 0, "all ResizeObservers disconnected on suspend");
  assert.equal(activeIntersectionTargets(), 0, "all IntersectionObservers disconnected on suspend");
  assert.equal(pane.listenerCount("scroll"), 0, "preview-pane scroll listener detached");
  assert.equal(fakeDoc.listenerCount("scroll"), 0, "summary document scroll detached");
  assert.equal(fakeWindow.listenerCount("resize"), 0, "summary window resize detached");
  assert.equal(fakeWindow.listenerCount("beforeprint"), 0, "markdown beforeprint detached");
  assert.equal(fakeDoc.listenerCount("pointerup"), 0, "selection gate pointerup detached");
  assert.equal(fakeDoc.listenerCount("pointercancel"), 0, "selection gate pointercancel detached");
  assert.equal(root.listenerCount("pointerdown"), 0, "selection gate pointerdown detached");

  // Mutate layout preference and fire pin-changed while suspended: deferred until resume().
  layoutPref = "unified";
  pinChangedCallback?.();
  viewFileCallbacks?.changed();
  assert.equal(root.dataset.layout, "split", "layout does not mutate offscreen while suspended");
  assert.equal(closeHeadLinksObserved, 0, "pin change does not mutate markdown while suspended");
  assert.equal(
    viewFileActionsCalls,
    actionsBeforeSuspend,
    "pin change does not repaint View file controls while suspended",
  );

  // Idempotent resume() reconnects everything and reconciles layout + pinDirty.
  handle.resume();
  handle.resume();
  flushRafs();

  const sectionsAfterResume = root.querySelectorAll(".diff-file");
  assert.equal(sectionsAfterResume.length, 3);
  for (let i = 0; i < sectionsBefore.length; i += 1) {
    assert.strictEqual(
      sectionsAfterResume[i],
      sectionsBefore[i],
      ".diff-file DOM identity === preserved across suspend/resume",
    );
  }
  assert.equal(root.dataset.layout, "unified", "diff.layout pref change reconciled on resume");
  assert.ok(root.querySelector(".diff-hunk-unified"), "reprojected to unified rows");
  assert.equal(closeHeadLinksObserved, 1, "pinDirty flushed closeHeadLinks on resume");
  assert.ok(
    viewFileActionsCalls > actionsBeforeSuspend,
    "pinDirty flushed repaintViewFileControls on resume",
  );
  assert.deepEqual(shortcuts.activeIds(), ["diff.layout", "diff.show"]);
  assert.equal(pane.listenerCount("scroll"), 1, "preview-pane scroll reattached");
  assert.equal(fakeDoc.listenerCount("scroll"), 1, "summary document scroll reattached");
  assert.equal(fakeWindow.listenerCount("resize"), 1, "summary window resize reattached");
  assert.equal(fakeWindow.listenerCount("beforeprint"), 1, "markdown beforeprint reattached");
  assert.equal(fakeDoc.listenerCount("pointerup"), 1, "selection gate pointerup reattached");
  assert.equal(root.listenerCount("pointerdown"), 1, "selection gate pointerdown reattached");
  assert.ok(activeResizeTargets() >= 2, "ResizeObservers reattached");
  assert.ok(activeIntersectionTargets() >= 2, "IntersectionObservers reattached");

  // Width reconciliation across suspend/resume:
  // 1) Switch pref back to split at wide width (1000px) -> split.
  handle.suspend();
  layoutPref = "split";
  handle.resume();
  assert.equal(root.dataset.layout, "split", "restored split at wide width");

  // 2) Shrink container below SPLIT_MIN_WIDTH_EM while suspended -> unified fallback on resume.
  handle.suspend();
  pane._explicitWidth = 440;
  handle.resume();
  assert.equal(root.dataset.layout, "unified", "narrow width reconciled to unified on resume");

  // 3) Widen container back while suspended -> split returns on resume.
  handle.suspend();
  pane._explicitWidth = 1000;
  handle.resume();
  assert.equal(
    root.dataset.layout,
    "split",
    "widened container reconciled back to split on resume",
  );

  // Terminal dispose() from active state cleans up once and ignores subsequent calls.
  handle.dispose();
  handle.dispose();
  handle.suspend();
  handle.resume();
  assert.equal(root.parentNode, null, "dispose removes diff-root");
  assert.deepEqual(shortcuts.activeIds(), []);
  assert.equal(activeResizeTargets(), 0);
  assert.equal(activeIntersectionTargets(), 0);
  assert.equal(pane.listenerCount("scroll"), 0);
  assert.equal(fakeDoc.listenerCount("scroll"), 0);
  assert.equal(fakeWindow.listenerCount("resize"), 0);
  assert.equal(fakeWindow.listenerCount("beforeprint"), 0);
  assert.equal(fakeDoc.listenerCount("pointerup"), 0);

  // Terminal dispose() from suspended state also cleans up cleanly once.
  const handle2 = diffView.mountDiffView(container, sampleDocument(), api, {
    changedFiles: changedFilesTree,
  });
  const root2 = container.querySelector(".diff-root");
  assert.ok(root2);
  assert.deepEqual(shortcuts.activeIds(), ["diff.layout", "diff.show"]);
  handle2.suspend();
  assert.deepEqual(shortcuts.activeIds(), []);
  handle2.dispose();
  handle2.dispose();
  handle2.resume();
  assert.equal(root2.parentNode, null);
  assert.deepEqual(shortcuts.activeIds(), []);
  assert.equal(activeResizeTargets(), 0);
  assert.equal(activeIntersectionTargets(), 0);
  assert.equal(pane.listenerCount("scroll"), 0);
  pane.remove();
}

async function testMountTypeFilteredSuspendResume() {
  resizeObservers.length = 0;
  intersectionObservers.length = 0;
  const shortcuts = createShortcutTracker();
  let registered = null;
  let layoutPref = "split";

  const pane = fakeDoc.createElement("div");
  pane.setAttribute("data-kpress-viewport", "");
  pane._explicitWidth = 1000;
  const container = fakeDoc.createElement("div");
  pane.append(container);
  fakeDoc.body.append(pane);

  fakeWindow.METABROWSER_SETTINGS = { BUILD_TAG: "b", STORE_TAG: "s" };
  fakeWindow.metabrowser = {
    ...painters,
    formatInteger: (n) => String(n),
    highlightSyntax: async () => null,
    isLargeTextPreview: () => true,
    langForPath: () => "",
    sourceKind: () => "git",
    filterControls: {
      ...realFilterControls,
      bind: () => () => {},
      keepFocus: () => () => {},
      focusMenu: () => null,
    },
    shortcuts: shortcuts.api,
    prefs: {
      get(key, fallback) {
        return key === "diff.layout" ? layoutPref : fallback;
      },
      set() {
        return true;
      },
    },
    registerView(_kind, _name, spec) {
      registered = spec;
    },
    loadChangedFilesTree: async () => changedFilesTree,
    async fetchPluginData(_plugin, _hook, params) {
      if (params.view === "types") {
        return { ".py": 2, ".md": 1, ".txt": 1 };
      }
      return validComparisonPayload();
    },
  };

  await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/index.js")).href
  );
  assert.ok(registered, "diff/index.js registered the diff view");

  const handle = await registered.render(container, {
    comparison: { left: "a".repeat(40), right: "b".repeat(40), base_policy: "direct" },
  });
  assert.ok(handle && typeof handle.suspend === "function" && typeof handle.resume === "function");

  const root = container.querySelector(".diff-root");
  assert.ok(root);
  const sectionsBefore = root.querySelectorAll(".diff-file");
  assert.ok(sectionsBefore.length >= 2);
  assert.deepEqual(
    shortcuts.activeIds(),
    ["diff.layout", "diff.show", "diff.type-filter"],
    "mountTypeFiltered attaches L, N, and Y",
  );

  // Idempotent suspend detaches L, N, Y and disconnects observers while preserving DOM.
  handle.suspend();
  handle.suspend();
  assert.deepEqual(shortcuts.activeIds(), [], "0 diff keys while mountTypeFiltered is suspended");
  assert.equal(activeResizeTargets(), 0);
  assert.equal(activeIntersectionTargets(), 0);
  assert.equal(pane.listenerCount("scroll"), 0);
  assert.equal(fakeDoc.listenerCount("pointerup"), 0);
  assert.strictEqual(root.querySelectorAll(".diff-file")[0], sectionsBefore[0]);

  // Change pref while suspended, then idempotent resume re-attaches L, N, Y and reconciles layout.
  layoutPref = "unified";
  handle.resume();
  handle.resume();
  assert.deepEqual(
    shortcuts.activeIds(),
    ["diff.layout", "diff.show", "diff.type-filter"],
    "mountTypeFiltered re-attaches L, N, and Y once on resume",
  );
  assert.equal(root.dataset.layout, "unified");
  assert.strictEqual(root.querySelectorAll(".diff-file")[0], sectionsBefore[0]);
  assert.ok(activeResizeTargets() >= 1);
  assert.ok(activeIntersectionTargets() >= 1);
  assert.equal(pane.listenerCount("scroll"), 1);
  assert.equal(fakeDoc.listenerCount("pointerup"), 1);

  // Terminal dispose from suspended state cleans up everything once.
  handle.suspend();
  handle.dispose();
  handle.dispose();
  handle.resume();
  assert.equal(root.parentNode, null);
  assert.deepEqual(shortcuts.activeIds(), []);
  assert.equal(activeResizeTargets(), 0);
  assert.equal(activeIntersectionTargets(), 0);
  assert.equal(pane.listenerCount("scroll"), 0);
  assert.equal(fakeDoc.listenerCount("pointerup"), 0);
  pane.remove();
}

async function main() {
  const diffView = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-view.js")).href
  );
  const diffMarkdown = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-markdown.js")).href
  );

  await testHydrationSchedulerPauseResume(diffView);
  await testMountDiffViewSuspendResume(diffView, diffMarkdown);
  await testMountTypeFilteredSuspendResume();
  console.log("diff suspend resume OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
