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
      record.handler({
        target: this,
        stopPropagation() {},
        preventDefault() {},
        ...event,
      });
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
    if (this.tagName === "TEMPLATE") {
      this.content = new FakeNode("#FRAGMENT");
    }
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
    if (/^[a-z]+$/i.test(selector)) {
      return this.tagName === selector.toUpperCase();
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
    this.implementation = {
      createHTMLDocument: () => ({
        createElement: (tag) => this.createElement(tag),
      }),
    };
  }

  createTextNode(text) {
    const node = new FakeNode("#TEXT");
    node.textContent = String(text);
    node.ownerDocument = this;
    return node;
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

  const fetchCalls = [];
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
    async fetchPluginData(_plugin, _hook, params, fetchOptions) {
      fetchCalls.push({ params, signal: fetchOptions?.signal ?? null });
      if (params.view === "types") {
        if (fetchOptions?.signal?.aborted) {
          throw new DOMException("aborted", "AbortError");
        }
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

  // C3: preloadChanges accepts an AbortSignal and returns a Promise for view=types prefetch.
  const commitSha = "c".repeat(40);
  const preloadAbort = new AbortController();
  const preloadPromise = registered.preloadChanges({ revision: commitSha }, preloadAbort.signal);
  assert.ok(
    preloadPromise && typeof preloadPromise.then === "function",
    "preloadChanges returns a Promise so callers can await or cancel view=types prefetch",
  );
  await preloadPromise;
  const typesCall = fetchCalls.find(
    (c) => c.params.revision === commitSha && c.params.view === "types",
  );
  assert.ok(typesCall, "preloadChanges fetched view=types for commit revision");

  // Aborting signal cancels waiting on an in-flight view=types prefetch immediately.
  const slowSha = "d".repeat(40);
  let resolveSlowTypes = null;
  const origFetch = fakeWindow.metabrowser.fetchPluginData;
  fakeWindow.metabrowser.fetchPluginData = (plugin, hook, params, fetchOptions) => {
    fetchCalls.push({ params, signal: fetchOptions?.signal ?? null });
    if (params.revision === slowSha && params.view === "types") {
      return new Promise((resolve) => {
        resolveSlowTypes = resolve;
      });
    }
    return origFetch(plugin, hook, params, fetchOptions);
  };
  try {
    const cancelController = new AbortController();
    let settled = false;
    const inflight = registered
      .preloadChanges({ revision: slowSha }, cancelController.signal)
      .then(() => {
        settled = true;
      });
    cancelController.abort();
    await inflight;
    assert.equal(settled, true, "C3: aborting signal settles preloadChanges Promise immediately");
    resolveSlowTypes?.({ ".py": 1 });
  } finally {
    fakeWindow.metabrowser.fetchPluginData = origFetch;
  }

  // Pre-aborted signal skips issuing view=types fetch altogether.
  const alreadyAborted = new AbortController();
  alreadyAborted.abort();
  const callsBeforeAborted = fetchCalls.length;
  await registered.preloadChanges({ revision: "e".repeat(40) }, alreadyAborted.signal);
  assert.equal(
    fetchCalls.slice(callsBeforeAborted).filter((c) => c.params.view === "types").length,
    0,
    "pre-aborted preloadChanges does not start view=types fetch",
  );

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

async function testFullSourceProgressCleanupAndAwaitingWidthResume(diffView) {
  resizeObservers.length = 0;
  intersectionObservers.length = 0;
  const shortcuts = createShortcutTracker();

  const surfaceMetaUpdates = [];
  const prevSurfaceStore = fakeWindow.MetabrowserSurfaceStore;
  fakeWindow.MetabrowserSurfaceStore = {
    shell: () => ({
      updateEntryMeta(host, meta) {
        surfaceMetaUpdates.push({ host, meta });
        return true;
      },
    }),
  };

  try {
    // ── A2: queueFullSource removes progressBox on suspend() so resume() never leaks or duplicates ──
    const pane = fakeDoc.createElement("div");
    pane.setAttribute("data-kpress-viewport", "");
    pane._explicitWidth = 1000;
    const host = fakeDoc.createElement("div");
    host.classList.add("preview-surface-host");
    const container = fakeDoc.createElement("div");
    host.append(container);
    pane.append(host);
    fakeDoc.body.append(pane);

    const gapRequests = [];
    diffView.setGapLoader((revision, filePath, ask, options) => {
      return new Promise((resolve, reject) => {
        gapRequests.push({ revision, filePath, ask, signal: options?.signal, resolve, reject });
      });
    });

    const api = {
      ...painters,
      highlightSyntax: async (source) =>
        source.split("\n").map((text) => [{ classes: ["hljs-keyword"], text }]),
      isLargeTextPreview: () => false,
      langForPath: () => "python",
      filterControls: {
        ...realFilterControls,
        bind: () => () => {},
        keepFocus: () => () => {},
      },
      shortcuts: shortcuts.api,
      prefs: {
        get: (_key, fallback) => fallback,
        set: () => true,
      },
    };

    const handle = diffView.mountDiffView(container, sampleDocument(true), api, {
      changedFiles: changedFilesTree,
      show: "full",
    });

    // Trigger IntersectionObserver for full-source read on the first file.
    for (const obs of intersectionObservers) {
      if (obs.targets.size > 0) {
        obs.callback([...obs.targets].map((target) => ({ target, isIntersecting: true })));
      }
    }
    await nextTick();
    assert.ok(gapRequests.length >= 1, "queueFullSource issued a full-source read");
    const body = container.querySelector(".diff-file-body");
    assert.ok(body);
    assert.equal(
      body.querySelectorAll(".diff-progress").length,
      1,
      "one progress box appended while full source is loading",
    );

    // Suspend while full-source read is in-flight: progressBox must be removed cleanly.
    handle.suspend();
    assert.equal(
      body.querySelectorAll(".diff-progress").length,
      0,
      "A2: suspend removes in-flight queueFullSource progressBox",
    );
    // Late resolution of the cancelled request must not mutate DOM.
    gapRequests[0].resolve({
      comparison_id: "cmp-1",
      path: "src/app.py",
      start: 1,
      line_count: 2,
      ends_with_newline: true,
      lines: ["x = 1", "y = 3"],
    });
    await nextTick();
    assert.equal(
      body.querySelectorAll(".diff-progress").length,
      0,
      "A2: late resolution after suspend leaves zero progress boxes",
    );

    // Resume re-queues full-source load with at most one progress box (no duplicates).
    handle.resume();
    for (const obs of intersectionObservers) {
      if (obs.targets.size > 0) {
        obs.callback([...obs.targets].map((target) => ({ target, isIntersecting: true })));
      }
    }
    await nextTick();
    assert.equal(
      body.querySelectorAll(".diff-progress").length,
      1,
      "A2: resume shows exactly one progress box (no duplication)",
    );
    for (let i = 0; i < 6 && surfaceMetaUpdates.length === 0; i += 1) {
      await nextTick();
    }
    assert.ok(
      surfaceMetaUpdates.some((entry) => entry.host === host),
      "C1: async syntax enhancement notified surface store updateEntryMeta for host",
    );
    handle.dispose();
    pane.remove();

    // ── B4: awaitingWidth stays pending when resumed at width 0, and enhances on drawAtFirstWidth ──
    resizeObservers.length = 0;
    intersectionObservers.length = 0;
    let syntaxCalls = 0;
    const paneZero = fakeDoc.createElement("div");
    paneZero.setAttribute("data-kpress-viewport", "");
    paneZero._explicitWidth = 0;
    const hostZero = fakeDoc.createElement("div");
    hostZero.classList.add("preview-surface-host");
    const containerZero = fakeDoc.createElement("div");
    hostZero.append(containerZero);
    paneZero.append(hostZero);
    fakeDoc.body.append(paneZero);

    const apiZero = {
      ...api,
      highlightSyntax: async (source) => {
        syntaxCalls += 1;
        return source.split("\n").map((text) => [{ classes: ["hljs-keyword"], text }]);
      },
    };

    const handleZero = diffView.mountDiffView(containerZero, sampleDocument(true), apiZero, {
      changedFiles: changedFilesTree,
    });
    const rootZero = containerZero.querySelector(".diff-root");
    assert.ok(rootZero);
    assert.equal(rootZero.dataset.layout, undefined, "awaitingWidth omits layout before width > 0");

    // Suspend immediately before first width and before enhancement runs.
    handleZero.suspend();
    await nextTick();
    assert.equal(syntaxCalls, 0, "enhancement was cancelled by suspend before width arrived");

    // Resume while width is still 0: must stay awaitingWidth and re-observe root.
    handleZero.resume();
    assert.equal(
      rootZero.dataset.layout,
      undefined,
      "B4: resume at width 0 keeps waiting for first non-zero width",
    );
    const activeWidthObserver = resizeObservers.find((obs) => obs.targets.has(rootZero));
    assert.ok(activeWidthObserver, "B4: ResizeObserver re-attached on resume at width 0");

    // First non-zero width report triggers drawAtFirstWidth and resumes enhancement!
    paneZero._explicitWidth = 1000;
    activeWidthObserver.callback([{ target: rootZero, contentRect: { width: 1000 } }]);
    assert.equal(rootZero.dataset.layout, "split", "B4: drawAtFirstWidth painted split layout");
    for (let i = 0; i < 6 && syntaxCalls === 0; i += 1) {
      await nextTick();
    }
    assert.ok(
      syntaxCalls > 0,
      "B4: intraline/syntax enhancement is NOT skipped after awaitingWidth suspend/resume",
    );
    handleZero.dispose();
    paneZero.remove();
  } finally {
    diffView.setGapLoader(null);
    fakeWindow.MetabrowserSurfaceStore = prevSurfaceStore;
  }
}

async function testStandaloneMountDiffSummarySuspendResume(diffView) {
  resizeObservers.length = 0;
  intersectionObservers.length = 0;
  const pane = fakeDoc.createElement("div");
  pane.setAttribute("data-kpress-viewport", "");
  pane._explicitWidth = 1000;
  const slot = fakeDoc.createElement("div");
  pane.append(slot);
  fakeDoc.body.append(pane);

  const summaryHandle = diffView.mountDiffSummary(
    slot,
    sampleDocument(),
    { ...painters },
    {
      changedFiles: changedFilesTree,
      openFile: () => {},
    },
  );
  assert.equal(typeof summaryHandle.suspend, "function", "B6: mountDiffSummary exposes suspend()");
  assert.equal(typeof summaryHandle.resume, "function", "B6: mountDiffSummary exposes resume()");

  const toggle = slot.querySelector(".diff-summary-toggle");
  assert.ok(toggle, "standalone summary renders toggle");
  toggle.dispatchLocal("click");
  for (let i = 0; i < 10 && fakeDoc.listenerCount("scroll") === 0; i += 1) {
    await nextTick();
  }
  assert.equal(fakeDoc.listenerCount("scroll"), 1, "standalone summary attached document scroll");
  assert.equal(fakeWindow.listenerCount("resize"), 1, "standalone summary attached window resize");
  assert.ok(activeResizeTargets() >= 1, "standalone summary attached ResizeObserver");

  summaryHandle.suspend();
  summaryHandle.suspend();
  assert.equal(fakeDoc.listenerCount("scroll"), 0, "B6: suspend detached document scroll");
  assert.equal(fakeWindow.listenerCount("resize"), 0, "B6: suspend detached window resize");
  assert.equal(activeResizeTargets(), 0, "B6: suspend disconnected ResizeObserver");

  summaryHandle.resume();
  summaryHandle.resume();
  assert.equal(fakeDoc.listenerCount("scroll"), 1, "B6: resume reattached document scroll");
  assert.equal(fakeWindow.listenerCount("resize"), 1, "B6: resume reattached window resize");
  assert.ok(activeResizeTargets() >= 1, "B6: resume reattached ResizeObserver");

  summaryHandle.dispose();
  assert.equal(fakeDoc.listenerCount("scroll"), 0);
  assert.equal(fakeWindow.listenerCount("resize"), 0);
  assert.equal(activeResizeTargets(), 0);
  pane.remove();
}

async function testMarkdownInFlightAskFullAndAskFoldSuspendResume(diffMarkdown) {
  intersectionObservers.length = 0;
  const surfaceMetaUpdates = [];
  const prevSurfaceStore = fakeWindow.MetabrowserSurfaceStore;
  fakeWindow.MetabrowserSurfaceStore = {
    shell: () => ({
      updateEntryMeta(host, meta) {
        surfaceMetaUpdates.push({ host, meta });
        return true;
      },
    }),
  };

  try {
    const pane = fakeDoc.createElement("div");
    pane.setAttribute("data-kpress-viewport", "");
    const host = fakeDoc.createElement("div");
    host.classList.add("preview-surface-host");
    const section = fakeDoc.createElement("section");
    const bar = fakeDoc.createElement("div");
    const end = fakeDoc.createElement("div");
    const source = fakeDoc.createElement("div");
    source.id = "md-f1";
    bar.append(end);
    section.append(bar, source);
    host.append(section);
    pane.append(host);
    fakeDoc.body.append(pane);

    const pendingLoads = [];
    let mutationsWhileSuspended = 0;
    let diagramsDrawnWhileSuspended = 0;
    let isSuspended = false;

    const concisePayload = {
      version: "markdown-diff-v1",
      status: "ready",
      view: "concise",
      source_only: false,
      count: 5,
      blocks: [
        { kind: "added", html: '<h1 id="intro">Intro</h1>' },
        { kind: "added", html: "<p>Mid change</p>" },
        { kind: "context", html: "<p>End</p>" },
      ],
      folds: [
        { at: 1, count: 1, lines: 5, withheld: true, ids: [] },
        { at: 3, count: 1, lines: 5, withheld: true, ids: [] },
      ],
    };
    const fullPayload = {
      version: "markdown-diff-v1",
      status: "ready",
      view: "full",
      source_only: false,
      count: 5,
      blocks: [
        { kind: "added", html: '<h1 id="intro">Intro</h1>' },
        { kind: "context", html: "<p>Fold 1</p>" },
        { kind: "added", html: "<p>Mid change</p>" },
        { kind: "context", html: "<p>Fold 2</p>" },
        { kind: "context", html: "<p>End</p>" },
      ],
      folds: [],
    };
    const foldPayload = {
      version: "markdown-diff-v1",
      status: "ready",
      at: 1,
      blocks: [{ kind: "context", html: "<p>Fold 1</p>" }],
    };

    const inert = {
      sanitizeNodes: () => [],
      kpressProse() {
        const prose = fakeDoc.createElement("div");
        prose.className = "kpress-prose";
        const heading = fakeDoc.createElement("h1");
        heading.setAttribute("id", "intro");
        prose.append(heading);
        return prose;
      },
    };

    const md = diffMarkdown.createMarkdownViews({
      controls: {
        ...realFilterControls,
        bind: () => () => {},
      },
      load(id, signal, ask) {
        return new Promise((resolve, reject) => {
          pendingLoads.push({ id, signal, ask, resolve, reject });
          signal.addEventListener(
            "abort",
            () => reject(new DOMException("aborted", "AbortError")),
            {
              once: true,
            },
          );
        });
      },
      ensureInert: async () => inert,
      loadStyles: async () => {},
      drawDiagrams() {
        if (isSuspended) {
          diagramsDrawnWhileSuspended += 1;
        }
        return { dispose() {} };
      },
      mutate(change) {
        if (isSuspended) {
          mutationsWhileSuspended += 1;
        }
        change();
      },
    });

    md.add({ section, bar, end, source, id: "md-1", format: "markdown" });
    md.observe(pane);

    // Report section intersecting so initial concise load starts.
    const fileObs1 = intersectionObservers.find((obs) => obs.targets.has(section));
    assert.ok(fileObs1);
    fileObs1.callback([{ target: section, isIntersecting: true }]);
    assert.equal(pendingLoads.length, 1);
    pendingLoads[0].resolve(concisePayload);
    for (let i = 0; i < 6; i += 1) {
      await nextTick();
    }

    // C1: rendered markdown with [id] upgraded surface entry to preferDetached: true.
    assert.ok(
      surfaceMetaUpdates.some(
        (entry) => entry.host === host && entry.meta?.preferDetached === true,
      ),
      "C1: rendered markdown with [id] upgraded surface entry to preferDetached: true",
    );

    // ── A3/B3 part 1: in-flight askFold aborted on suspend(), zero DOM mutation while suspended, cleanly fills on resume() ──
    const foldControl = section.querySelector(".diff-fold-control");
    assert.ok(foldControl, "concise view rendered a fold control");
    foldControl.dispatchLocal("click");
    assert.equal(foldControl.getAttribute("aria-busy"), "true");
    assert.equal(pendingLoads.length, 2);
    assert.equal(pendingLoads[1].ask?.blocks, "1-2");
    const foldSignal = pendingLoads[1].signal;

    isSuspended = true;
    md.suspend();
    assert.equal(foldSignal.aborted, true, "A3: suspend aborted in-flight askFold controller");
    assert.equal(
      foldControl.getAttribute("aria-busy"),
      null,
      "A3: suspend cleared aria-busy on fold control",
    );
    const progressEl = section.querySelector(".diff-markdown-progress");
    assert.ok(progressEl);
    assert.equal(
      progressEl.classList.contains("mb-delayed-loading"),
      false,
      "A3: suspend cleared drawProgress loading class",
    );
    await nextTick();
    assert.equal(
      mutationsWhileSuspended,
      0,
      "A3: suspended askFold abort never mutates DOM or calls fillFold",
    );
    assert.equal(
      diagramsDrawnWhileSuspended,
      0,
      "A3: suspended askFold never invokes syncDiagrams on null chunkObserver",
    );
    assert.equal(
      foldControl.textContent.includes("Could not load"),
      false,
      "A3: suspended askFold abort never marks fold failed",
    );

    // Resume retries the open fold cleanly against the re-attached chunkObserver.
    isSuspended = false;
    md.resume(pane);
    assert.equal(pendingLoads.length, 3, "A3: resume re-requested open unfilled fold");
    assert.equal(pendingLoads[2].ask?.blocks, "1-2");
    pendingLoads[2].resolve(foldPayload);
    await nextTick();
    assert.equal(foldControl.getAttribute("aria-busy"), null);
    assert.ok(
      section.querySelector(".diff-markdown-fold")?.children.length > 0,
      "A3: resumed fold populated its blocks cleanly",
    );

    // ── A3/B3 part 2: in-flight askFull aborted on suspend() (incl. 429 retry timer), never stuck in upgrading UI or Concise ──
    const fileObsAfterFold = intersectionObservers.find((obs) => obs.targets.has(section));
    assert.ok(fileObsAfterFold);
    fileObsAfterFold.callback([{ target: section, isIntersecting: true }]);
    const expandBtn = section.querySelector(".diff-file-view");
    assert.ok(expandBtn, "expand unchanged sections button present");
    expandBtn.dispatchLocal("click");
    assert.equal(pendingLoads.length, 4, "askFull started on expand click");
    assert.equal(pendingLoads[3].ask?.view, "full");
    assert.equal(expandBtn.disabled, true, "expand button disabled while upgrading");
    const fullSignal = pendingLoads[3].signal;

    // Simulate a 429 so askMore enters its retry timer before suspend().
    pendingLoads[3].reject({ status: 429 });
    await nextTick();

    isSuspended = true;
    md.suspend();
    assert.equal(fullSignal.aborted, true, "A3/B3: suspend aborted askFull + 429 retry timer");
    assert.equal(
      progressEl.classList.contains("mb-delayed-loading"),
      false,
      "A3/B3: suspend cleared progress DOM for askFull",
    );
    await nextTick();
    assert.equal(mutationsWhileSuspended, 0, "A3/B3: zero DOM mutations while suspended");

    // Resume reconciles upgrading UI and re-issues askFull once visible.
    isSuspended = false;
    md.resume(pane);
    assert.equal(expandBtn.disabled, false, "B3: expand button no longer stuck disabled on resume");
    const fallbackEl = section.querySelector(".diff-availability");
    assert.ok(fallbackEl);
    assert.equal(
      fallbackEl.textContent.includes("Could not show the full document"),
      false,
      "B3: aborted askFull did not latch fullFailed",
    );
    const fileObs2 = intersectionObservers.find((obs) => obs.targets.has(section));
    assert.ok(fileObs2);
    fileObs2.callback([{ target: section, isIntersecting: true }]);
    assert.equal(pendingLoads.length, 5, "B3: resume + intersection re-issued askFull");
    assert.equal(pendingLoads[4].ask?.view, "full");
    pendingLoads[4].resolve(fullPayload);
    for (let i = 0; i < 4; i += 1) {
      await nextTick();
    }
    assert.equal(
      section.querySelectorAll(".diff-fold-control").length,
      0,
      "B3: Full view painted cleanly after resume (no folds left)",
    );

    md.dispose();
    pane.remove();

    // ── A3/B3 part 3: askFull completes into model cache while suspended -> resume() paints Full directly ──
    intersectionObservers.length = 0;
    const pane2 = fakeDoc.createElement("div");
    pane2.setAttribute("data-kpress-viewport", "");
    const section2 = fakeDoc.createElement("section");
    const bar2 = fakeDoc.createElement("div");
    const end2 = fakeDoc.createElement("div");
    const source2 = fakeDoc.createElement("div");
    source2.id = "md-f2";
    bar2.append(end2);
    section2.append(bar2, source2);
    pane2.append(section2);
    fakeDoc.body.append(pane2);

    const loads2 = [];
    let mutationsWhileSuspended2 = 0;
    let isSuspended2 = false;
    const md2 = diffMarkdown.createMarkdownViews({
      controls: {
        ...realFilterControls,
        bind: () => () => {},
      },
      load(id, signal, ask) {
        return new Promise((resolve) => {
          loads2.push({ id, signal, ask, resolve });
        });
      },
      ensureInert: async () => inert,
      loadStyles: async () => {},
      mutate(change) {
        if (isSuspended2) {
          mutationsWhileSuspended2 += 1;
        }
        change();
      },
    });
    md2.add({
      section: section2,
      bar: bar2,
      end: end2,
      source: source2,
      id: "md-2",
      format: "markdown",
    });
    md2.observe(pane2);
    const obs2 = intersectionObservers.find((obs) => obs.targets.has(section2));
    assert.ok(obs2);
    obs2.callback([{ target: section2, isIntersecting: true }]);
    loads2[0].resolve(concisePayload);
    for (let i = 0; i < 6; i += 1) {
      await nextTick();
    }
    const expandBtn2 = section2.querySelector(".diff-file-view");
    assert.ok(expandBtn2);
    expandBtn2.dispatchLocal("click");
    assert.equal(loads2.length, 2);
    assert.equal(loads2[1].ask?.view, "full");

    isSuspended2 = true;
    md2.suspend();
    // Cached promise resolves while suspended: updates model cache with zero DOM mutations.
    loads2[1].resolve(fullPayload);
    await nextTick();
    assert.equal(
      mutationsWhileSuspended2,
      0,
      "B3: cached askFull resolution never mutates DOM while suspended",
    );
    assert.ok(
      section2.querySelectorAll(".diff-fold-control").length > 0,
      "B3: folds stay untouched while suspended",
    );

    // Resume reconciles directly to Full without needing another network request!
    isSuspended2 = false;
    md2.resume(pane2);
    assert.equal(loads2.length, 2, "B3: resume used cached Full blocks without redundant refetch");
    assert.equal(
      section2.querySelectorAll(".diff-fold-control").length,
      0,
      "B3: resume painted Full view directly from cached blocks",
    );
    md2.dispose();
    pane2.remove();
  } finally {
    fakeWindow.MetabrowserSurfaceStore = prevSurfaceStore;
  }
}

async function testTypeFilterInFlightSelectSuspendResume(diffTypeFilter) {
  const whole = sampleDocument();
  const narrowed = {
    ...sampleDocument(),
    manifest: {
      files: [sampleDocument().manifest.files[0]],
      totals: { files: 1, additions: 1, deletions: 1, exact: true },
      truncated: false,
    },
  };

  let mountCount = 0;
  let currentActiveShortcuts = 0;
  const currentFileCallbacks = [];
  const loadRequests = [];

  const filter = diffTypeFilter.createTypeFilter({
    whole,
    load(types, signal) {
      return new Promise((resolve) => {
        // Deliberately keep manual resolve without rejecting on abort to prove even a racing
        // in-flight resolution while suspended cannot mount or leak callbacks!
        loadRequests.push({ types, signal, resolve });
      });
    },
    counts: () => new Promise(() => {}),
    mount(_doc, narrowedInfo) {
      mountCount += 1;
      let handleSuspended = false;
      currentActiveShortcuts += 2; // L and N
      const file = { kind: "file", fileId: narrowedInfo ? "narrow-f1" : "whole-f1" };
      return {
        scrollToFile: () => {},
        fileForPath: () => ({ kind: "absent" }),
        sectionForPath: () => null,
        pathForSection: () => null,
        currentFile: () => file,
        firstScreen: () => Promise.resolve(),
        onCurrentFile(listener) {
          listener(file);
          return () => {};
        },
        cancelPending: () => {},
        suspend() {
          if (!handleSuspended) {
            handleSuspended = true;
            currentActiveShortcuts -= 2;
          }
        },
        resume() {
          if (handleSuspended) {
            handleSuspended = false;
            currentActiveShortcuts += 2;
          }
        },
        dispose() {
          if (!handleSuspended) {
            currentActiveShortcuts -= 2;
          }
        },
      };
    },
    paint: () => {},
  });

  filter.facade.onCurrentFile((file) => currentFileCallbacks.push(file?.fileId ?? null));
  assert.deepEqual(currentFileCallbacks, ["whole-f1"]);
  assert.equal(mountCount, 1);
  assert.equal(currentActiveShortcuts, 2);

  // Start an in-flight select() fetch, then suspend before it settles.
  const selectPromise = filter.select([".py"]);
  assert.equal(loadRequests.length, 1);
  assert.equal(loadRequests[0].types, ".py");

  filter.facade.suspend();
  assert.equal(loadRequests[0].signal.aborted, true, "B2: suspend aborted in-flight select() load");
  assert.equal(currentActiveShortcuts, 0, "B2: zero shortcuts while suspended");

  // Resolve the racing old load while suspended: must NOT mount, attach shortcuts, or leak onCurrentFile!
  loadRequests[0].resolve(narrowed);
  await selectPromise;
  await nextTick();
  assert.equal(mountCount, 1, "B2: racing select() never mounted a diff view while suspended");
  assert.equal(
    currentActiveShortcuts,
    0,
    "B2: racing select() never attached shortcuts while suspended",
  );
  assert.deepEqual(
    currentFileCallbacks,
    ["whole-f1"],
    "B2: zero leaked onCurrentFile callbacks while suspended",
  );

  // Resume reconciles the aborted selection cleanly while active.
  filter.facade.resume();
  assert.equal(loadRequests.length, 2, "B2: resume retried aborted selection");
  assert.equal(loadRequests[1].signal.aborted, false);
  loadRequests[1].resolve(narrowed);
  await nextTick();
  assert.equal(mountCount, 2, "B2: resumed selection mounted narrowed diff cleanly");
  assert.equal(currentActiveShortcuts, 2);
  assert.deepEqual(currentFileCallbacks, ["whole-f1", "narrow-f1"]);

  filter.facade.dispose();
  assert.equal(currentActiveShortcuts, 0);
}

async function main() {
  const diffView = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-view.js")).href
  );
  const diffMarkdown = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-markdown.js")).href
  );
  const diffTypeFilter = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-type-filter.js"))
      .href
  );

  await testHydrationSchedulerPauseResume(diffView);
  await testMountDiffViewSuspendResume(diffView, diffMarkdown);
  await testMountTypeFilteredSuspendResume();
  await testFullSourceProgressCleanupAndAwaitingWidthResume(diffView);
  await testStandaloneMountDiffSummarySuspendResume(diffView);
  await testMarkdownInFlightAskFullAndAskFoldSuspendResume(diffMarkdown);
  await testTypeFilterInFlightSelectSuspendResume(diffTypeFilter);
  console.log("diff suspend resume OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
