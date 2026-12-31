// Browserless DOM behavioral tests for the four scroll-jank fixes (mb-v01t):
//   1. static/structured-tree.js: rAF-throttled scroll + [firstIdx, lastIdx] range cache
//   2. builtin_plugins/markdown/inert-toc.js: passive scroll, single viewport rect read, O(1) setActive
//   3. builtin_plugins/github/pull-page.js: O(log N) placeAtBlocks + O(1) scrollTopOfBlocks
//   4. builtin_plugins/diff/diff-summary.js: cached scroll-container lookup in viewOf()

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");

function testStructuredTreeScrollCaching() {
  class MiniElement {
    constructor(tag) {
      this.tagName = tag.toUpperCase();
      this.className = "";
      this.style = {};
      this.children = [];
      this.parentNode = null;
      this.scrollTop = 0;
      this.clientHeight = 360;
      this.isConnected = true;
      this.listeners = new Map();
      this._innerHTML = "";
      this.innerHTMLWrites = 0;
      this.attributes = new Map();
      this.classList = {
        add: (...names) => {
          const set = new Set(this.className.split(/\s+/).filter(Boolean));
          for (const name of names) {
            set.add(name);
          }
          this.className = [...set].join(" ");
        },
        contains: (name) => this.className.split(/\s+/).includes(name),
        remove: (name) => {
          this.className = this.className
            .split(/\s+/)
            .filter((item) => item && item !== name)
            .join(" ");
        },
      };
    }
    get innerHTML() {
      return this._innerHTML;
    }
    set innerHTML(value) {
      this.innerHTMLWrites += 1;
      this._innerHTML = String(value);
    }
    appendChild(child) {
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    addEventListener(type, fn, options) {
      this.listeners.set(type, { fn, options });
    }
    removeEventListener(type, fn) {
      const entry = this.listeners.get(type);
      if (entry && entry.fn === fn) {
        this.listeners.delete(type);
      }
    }
    contains() {
      return false;
    }
    querySelector() {
      return null;
    }
    querySelectorAll() {
      return [];
    }
    getAttribute(name) {
      return this.attributes.get(name) ?? null;
    }
    setAttribute(name, value) {
      this.attributes.set(name, String(value));
    }
  }

  let nextFrameId = 1;
  const pendingFrames = new Map();
  const canceledFrames = [];
  const sandbox = {
    console,
    document: {
      activeElement: null,
      createElement: (tag) => new MiniElement(tag),
    },
    getComputedStyle: () => ({
      getPropertyValue: () => "18",
    }),
    requestAnimationFrame: (callback) => {
      const id = nextFrameId++;
      pendingFrames.set(id, callback);
      return id;
    },
    cancelAnimationFrame: (id) => {
      canceledFrames.push(id);
      pendingFrames.delete(id);
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;

  for (const file of ["structured-preview.js", "structured-tree.js"]) {
    const filePath = path.join(repoRoot, "src/metabrowser/static", file);
    vm.runInNewContext(fs.readFileSync(filePath, "utf8"), sandbox, { filename: filePath });
  }

  const parsed = {};
  for (let i = 0; i < 400; i += 1) {
    parsed[`item_${i}`] = { nested: i };
  }

  const container = new MiniElement("div");
  const handle = sandbox.__structuredTree.renderInlineTree(
    container,
    parsed,
    { virtualize: true, expandRoot: true },
    new Set(["$"]),
  );

  const viewport = container.children[0];
  const spacer = viewport.children[0];
  assert.equal(viewport.className, "tree-viewport");
  assert.equal(spacer.innerHTMLWrites, 1, "initial mount writes spacer.innerHTML once");
  assert.equal(
    viewport.listeners.get("scroll")?.options?.passive,
    true,
    "scroll listener is passive",
  );

  const flushFrames = () => {
    const batch = [...pendingFrames.entries()];
    pendingFrames.clear();
    for (const [, fn] of batch) {
      fn();
    }
  };

  // First scroll from 0 -> 1 crosses an exact row-height multiple (clientHeight 360 = 20 * 18,
  // so lastIdx advances from 26 to 27). Subsequent sub-row scrolls within [0, 27] coalesce
  // into a single rAF and perform ZERO innerHTML writes.
  const onScroll = viewport.listeners.get("scroll").fn;
  viewport.scrollTop = 1;
  onScroll();
  flushFrames();
  assert.equal(spacer.innerHTMLWrites, 2, "crossing lastIdx boundary writes once");

  viewport.scrollTop = 2;
  onScroll();
  viewport.scrollTop = 5;
  onScroll();
  viewport.scrollTop = 17;
  onScroll();
  assert.equal(pendingFrames.size, 1, "multiple scroll events coalesce into a single rAF");
  flushFrames();
  assert.equal(spacer.innerHTMLWrites, 2, "steady-range scroll does zero innerHTML writes");

  // Scrolling past the row/overscan boundary triggers exactly one write.
  viewport.scrollTop = 200;
  onScroll();
  assert.equal(pendingFrames.size, 1);
  flushFrames();
  assert.equal(
    spacer.innerHTMLWrites,
    3,
    "crossing [firstIdx, lastIdx] writes spacer.innerHTML once",
  );

  // Another sub-row scroll inside the new window does zero writes.
  viewport.scrollTop = 204;
  onScroll();
  flushFrames();
  assert.equal(
    spacer.innerHTMLWrites,
    3,
    "steady-range scroll after window shift does zero innerHTML writes",
  );

  // Click toggling a row forces re-render even when scrollTop is unchanged, and cancels pending rAF.
  viewport.scrollTop = 205;
  onScroll();
  assert.equal(pendingFrames.size, 1);
  const fakeRow = new MiniElement("div");
  fakeRow.className = "srow srow-container";
  fakeRow.setAttribute("data-path", "$/0");
  fakeRow.parentNode = viewport;
  viewport.listeners.get("click").fn({ target: fakeRow });
  assert.equal(pendingFrames.size, 0, "rebuild cancels any pending scroll rAF");
  assert.equal(spacer.innerHTMLWrites, 4, "expand/collapse forces re-render");

  // Disconnected viewport guards against rendering after detach.
  viewport.scrollTop = 600;
  onScroll();
  viewport.isConnected = false;
  flushFrames();
  assert.equal(spacer.innerHTMLWrites, 4, "disconnected viewport skips innerHTML write");

  // dispose() cancels pending rAF and removes scroll listener.
  viewport.isConnected = true;
  viewport.scrollTop = 900;
  onScroll();
  assert.equal(pendingFrames.size, 1);
  const queuedId = [...pendingFrames.keys()][0];
  handle.dispose();
  assert.ok(canceledFrames.includes(queuedId), "dispose cancels pending rAF");
  assert.equal(viewport.listeners.has("scroll"), false, "dispose removes scroll listener");
}

async function testInertTocScrollEfficiency() {
  const { buildInertToc, wireInertToc } = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/inert-toc.js")).href
  );

  class SpyElement {
    constructor(tag) {
      this.nodeType = 1;
      this.tagName = tag.toUpperCase();
      this.attributes = new Map();
      this.childNodes = [];
      this.parentElement = null;
      this.scrollTop = 0;
      this.clientHeight = 800;
      this.addedListeners = [];
      this.removedListeners = [];
      this.listeners = new Map();
      this.rectCalls = 0;
      this.toggleCalls = 0;
      this.setAttrCalls = 0;
      this.removeAttrCalls = 0;
      const el = this;
      this.classList = {
        add: (...names) => el._setClasses([...el._classes(), ...names]),
        contains: (name) => el._classes().includes(name),
        toggle(name, force) {
          el.toggleCalls += 1;
          const on = force ?? !el._classes().includes(name);
          const next = el._classes().filter((c) => c !== name);
          if (on) {
            next.push(name);
          }
          el._setClasses(next);
          return on;
        },
      };
    }
    _classes() {
      return (this.attributes.get("class") ?? "").split(/\s+/).filter(Boolean);
    }
    _setClasses(names) {
      this.attributes.set("class", [...new Set(names)].join(" "));
    }
    get className() {
      return this.attributes.get("class") ?? "";
    }
    set className(v) {
      this.attributes.set("class", v);
    }
    getAttribute(name) {
      return this.attributes.has(name) ? this.attributes.get(name) : null;
    }
    setAttribute(name, value) {
      this.setAttrCalls += 1;
      this.attributes.set(name, String(value));
    }
    removeAttribute(name) {
      this.removeAttrCalls += 1;
      this.attributes.delete(name);
    }
    append(...nodes) {
      for (const node of nodes) {
        node.parentElement = this;
        this.childNodes.push(node);
      }
    }
    addEventListener(type, listener, options) {
      this.addedListeners.push({ type, listener, options });
      const set = this.listeners.get(type) ?? new Set();
      set.add(listener);
      this.listeners.set(type, set);
    }
    removeEventListener(type, listener, options) {
      this.removedListeners.push({ type, listener, options });
      this.listeners.get(type)?.delete(listener);
    }
    dispatch(type) {
      for (const fn of [...(this.listeners.get(type) ?? [])]) {
        fn({ type, target: this });
      }
    }
    descendants() {
      return this.childNodes
        .filter((n) => n.nodeType === 1)
        .flatMap((n) => [n, ...n.descendants()]);
    }
    matches(selector) {
      if (selector === "[data-kpress-viewport]") {
        return this.attributes.has("data-kpress-viewport");
      }
      const idMatch = /^\[id="([^"]+)"\]$/.exec(selector);
      if (idMatch) {
        return this.getAttribute("id") === idMatch[1];
      }
      if (selector.startsWith(".")) {
        return this._classes().includes(selector.slice(1));
      }
      if (selector === "a.toc-link") {
        return this.tagName === "A" && this._classes().includes("toc-link");
      }
      return false;
    }
    closest(selector) {
      for (let el = this; el; el = el.parentElement) {
        if (el.matches(selector)) {
          return el;
        }
      }
      return null;
    }
    querySelectorAll(selector) {
      return this.descendants().filter((el) => el.matches(selector));
    }
    querySelector(selector) {
      return this.querySelectorAll(selector)[0] ?? null;
    }
  }

  const doc = {
    createElement: (tag) => new SpyElement(tag),
    createTextNode: (value) => ({ nodeType: 3, nodeValue: value, parentElement: null }),
  };

  const viewport = new SpyElement("main");
  viewport.setAttribute("data-kpress-viewport", "");
  viewport.getBoundingClientRect = () => {
    viewport.rectCalls += 1;
    return { top: 40, height: 800, bottom: 840, width: 1000 };
  };

  const mounted = new SpyElement("div");
  mounted.getBoundingClientRect = () => ({
    top: 40 - viewport.scrollTop,
    bottom: 10_040 - viewport.scrollTop,
    width: 1000,
    height: 10_000,
  });
  const article = new SpyElement("article");
  mounted.append(article);
  viewport.append(mounted);

  const headings = [];
  const tocEntries = [];
  for (let i = 0; i < 10; i += 1) {
    const id = `user-content-s${i}`;
    const h = new SpyElement("h2");
    h.setAttribute("id", id);
    h.getBoundingClientRect = () => ({
      top: 40 + i * 1000 - viewport.scrollTop,
      width: 800,
      height: 30,
    });
    article.append(h);
    headings.push(h);
    tocEntries.push({ level: 2, title: `Section ${i}`, href: `#${id}` });
  }
  const prevWindow = global.window;
  global.window = { MetabrowserIcons: {} };
  let built;
  try {
    built = buildInertToc(doc, tocEntries);
  } finally {
    global.window = prevWindow;
  }
  assert.ok(built);
  article.append(...built);

  const frames = [];
  const flush = () => {
    for (const fn of frames.splice(0)) {
      fn();
    }
  };
  const windowTarget = new SpyElement("window");
  windowTarget.innerHeight = 800;
  windowTarget.scrollY = 0;

  const dispose = wireInertToc(article, {
    schedule: (cb) => frames.push(cb),
    cancel: () => {},
    windowTarget,
  });

  // 1. Passive scroll listener registration.
  const scrollReg = viewport.addedListeners.find((entry) => entry.type === "scroll");
  assert.ok(scrollReg, "scroll listener registered on viewport");
  assert.deepEqual(scrollReg.options, { passive: true }, "scroll listener uses { passive: true }");

  // 2. Viewport rect read strictly once on initial update.
  assert.equal(viewport.rectCalls, 1, "initial update reads viewport rect once");

  const links = article.querySelectorAll("a.toc-link");
  assert.equal(links.length, 10);
  assert.equal(links[0].classList.contains("active"), true);
  assert.equal(links[0].getAttribute("data-active"), "true");

  const resetSpies = () => {
    viewport.rectCalls = 0;
    for (const link of links) {
      link.toggleCalls = 0;
      link.setAttrCalls = 0;
      link.removeAttrCalls = 0;
    }
  };

  // 3. Scrolling while active section is unchanged mutates ZERO TOC links and reads rect ONCE.
  resetSpies();
  viewport.scrollTop = 100;
  viewport.dispatch("scroll");
  flush();
  assert.equal(viewport.rectCalls, 1, "scroll update reads viewport rect strictly once");
  const unchangedMutations = links.reduce(
    (sum, link) => sum + link.toggleCalls + link.setAttrCalls + link.removeAttrCalls,
    0,
  );
  assert.equal(unchangedMutations, 0, "unchanged active heading mutates zero TOC links");

  // 4. Crossing to section 5 touches ONLY link 0 (clear) and link 5 (set),
  // AND B7: reads layout (getBoundingClientRect) BEFORE mutating toggle.classList.
  resetSpies();
  const toggle = article.querySelector(".kpress-toc-toggle");
  assert.ok(toggle, "inert TOC toggle element exists");
  const order = [];
  const origToggle = toggle.classList.toggle.bind(toggle.classList);
  toggle.classList.toggle = (name, force) => {
    order.push(`write:${name}`);
    return origToggle(name, force);
  };
  const origH0Rect = headings[0].getBoundingClientRect.bind(headings[0]);
  headings[0].getBoundingClientRect = () => {
    order.push("read:heading");
    return origH0Rect();
  };
  viewport.scrollTop = 5100;
  viewport.dispatch("scroll");
  flush();
  const firstWriteIdx = order.indexOf("write:show-toggle");
  const lastReadIdx = order.lastIndexOf("read:heading");
  assert.ok(
    firstWriteIdx > lastReadIdx,
    `B7: expected all heading layout reads before toggle class write, got ${JSON.stringify(order)}`,
  );
  assert.equal(viewport.rectCalls, 1, "section-change update reads viewport rect once");
  assert.equal(links[0].classList.contains("active"), false);
  assert.equal(links[0].getAttribute("data-active"), null);
  assert.equal(links[5].classList.contains("active"), true);
  assert.equal(links[5].getAttribute("data-active"), "true");
  for (let i = 0; i < links.length; i += 1) {
    if (i === 0 || i === 5) {
      assert.equal(links[i].toggleCalls, 1, `link ${i} toggled once`);
    } else {
      assert.equal(
        links[i].toggleCalls + links[i].setAttrCalls + links[i].removeAttrCalls,
        0,
        `untouched link ${i} has zero mutations`,
      );
    }
  }

  // 5. Disposal passes matching options to removeEventListener.
  dispose();
  const scrollRemoved = viewport.removedListeners.find((entry) => entry.type === "scroll");
  assert.ok(scrollRemoved, "scroll listener removed on dispose");
  assert.deepEqual(scrollRemoved.options, { passive: true });
}

async function testPullPageBinarySearchKeepPlace() {
  const { mutationsAffectPlaceBlocks, placeAt, placeAtBlocks, scrollTopOf, scrollTopOfBlocks } =
    await import(
      pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pull-page.js")).href
    );

  // B6: mutations inside .diff-file-body never invalidate PLACE_BLOCKS cache,
  // while adding/removing .diff-file or toggling hidden on a block does.
  const prevElement = global.Element;
  class MockElement {
    constructor(cls, inDiffBody = false) {
      this.cls = cls;
      this.inDiffBody = inDiffBody;
    }
    closest(sel) {
      return sel === ".diff-file-body" && this.inDiffBody ? this : null;
    }
    matches(sel) {
      return sel.includes(this.cls);
    }
    querySelector() {
      return null;
    }
  }
  global.Element = MockElement;
  try {
    const insideDiff = new MockElement(".diff-line", true);
    assert.equal(
      mutationsAffectPlaceBlocks([
        { type: "childList", target: insideDiff, addedNodes: [insideDiff], removedNodes: [] },
      ]),
      false,
      "diff-file-body hydration must not invalidate cached PLACE_BLOCKS",
    );
    const diffCard = new MockElement(".diff-file", false);
    const container = new MockElement(".github-pull-body", false);
    assert.equal(
      mutationsAffectPlaceBlocks([
        { type: "childList", target: container, addedNodes: [diffCard], removedNodes: [] },
      ]),
      true,
      "adding a .diff-file must invalidate cached PLACE_BLOCKS",
    );
    assert.equal(
      mutationsAffectPlaceBlocks([
        { type: "attributes", target: diffCard, addedNodes: [], removedNodes: [] },
      ]),
      true,
      "toggling hidden on a .diff-file must invalidate cached visible indices",
    );
  } finally {
    global.Element = prevElement;
  }

  // Empty list.
  assert.deepEqual(
    placeAtBlocks(0, () => ({ top: 0 }), 40, 250),
    placeAt([], 250),
  );
  assert.equal(
    scrollTopOfBlocks({ block: 0, offset: 10, top: 10 }, 0, () => 0),
    null,
  );

  // Duplicate tops & tie-breaking match placeAt identically.
  const dupTops = [120, 200, 200, 200, 450];
  for (const scrollTop of [0, 119, 120, 199, 200, 201, 449, 450, 900]) {
    const viewTop = 48;
    const expected = placeAt(dupTops, scrollTop);
    const actual = placeAtBlocks(
      dupTops.length,
      (i) => ({ top: dupTops[i] - scrollTop + viewTop, width: 800, height: 0 }),
      viewTop,
      scrollTop,
    );
    assert.deepEqual(actual, expected, `duplicate tops at scrollTop=${scrollTop}`);
  }

  // 1,000 blocks: O(log N) layout reads and exact parity with placeAt.
  const n = 1000;
  const tops = Array.from({ length: n }, (_, i) => 120 + i * 240);
  const viewTop = 48;
  for (let probe = 0; probe < 25; probe += 1) {
    const scrollTop = probe === 0 ? 30 : 120 + Math.floor((probe / 24) * (n * 240));
    let reads = 0;
    const actual = placeAtBlocks(
      n,
      (i) => {
        reads += 1;
        return { top: tops[i] - scrollTop + viewTop, width: 900, height: 220 };
      },
      viewTop,
      scrollTop,
    );
    assert.deepEqual(actual, placeAt(tops, scrollTop), `1000 blocks parity at ${scrollTop}`);
    assert.ok(reads <= 12, `expected O(log N) <= 12 reads for 1000 blocks, got ${reads}`);
  }

  // Hidden (display: none -> 0x0 rect with top=0) blocks never hijack the anchor.
  const withHidden = [
    { top: 100, width: 800, height: 200 },
    { top: 300, width: 800, height: 200 },
    { top: 0, width: 0, height: 0 }, // hidden in the middle
    { top: 500, width: 800, height: 200 },
    { top: 0, width: 0, height: 0 }, // hidden at the end
  ];
  const scrollTop = 350;
  const hiddenActual = placeAtBlocks(
    withHidden.length,
    (i) => {
      const b = withHidden[i];
      return b.width === 0 && b.height === 0
        ? b
        : { top: b.top - scrollTop + viewTop, width: b.width, height: b.height };
    },
    viewTop,
    scrollTop,
  );
  assert.deepEqual(hiddenActual, { block: 1, offset: 50, top: 350 });

  // scrollTopOfBlocks reads strictly 1 block's top and matches scrollTopOf.
  const cases = [
    [{ block: -1, offset: 0, top: 80 }, undefined],
    [{ block: -1, offset: 0, top: 500 }, undefined],
    [{ block: 420, offset: 35, top: 100_955 }, undefined],
    [{ block: 420, offset: 35, top: 100_955, file: "a.js" }, 700],
    [{ block: 420, offset: 35, top: 100_955, file: "gone.js" }, -1],
    [{ block: 5000, offset: 12, top: 999_999 }, undefined],
  ];
  for (const [place, fileBlock] of cases) {
    let reads = 0;
    const actual = scrollTopOfBlocks(
      place,
      n,
      (i) => {
        reads += 1;
        return tops[i];
      },
      fileBlock,
    );
    assert.equal(actual, scrollTopOf(place, tops, fileBlock));
    assert.equal(reads, 1, "scrollTopOfBlocks performs strictly one block read");
  }
}

async function testDiffSummaryCachedScrollContainer() {
  const sharedTree = require("./changed-files-tree-fixture.js").changedFilesTree();
  const { changeLineNodes } = require("./changed-files-tree-fixture.js").shellPainters();

  class FakeNode {
    constructor(tag, overflowY = "visible") {
      this.tagName = tag.toUpperCase();
      this.overflowY = overflowY;
      this.children = [];
      this.parentElement = null;
      this.parentNode = null;
      this.isConnected = true;
      this.dataset = {};
      this.attributes = new Map();
      this.box = { top: 0, bottom: 500 };
      this.style = {
        setProperty() {},
      };
      this.classList = {
        toggle() {},
      };
    }
    get firstElementChild() {
      return this.children[0] ?? null;
    }
    get nextElementSibling() {
      if (!this.parentElement) {
        return null;
      }
      const idx = this.parentElement.children.indexOf(this);
      return idx >= 0 ? (this.parentElement.children[idx + 1] ?? null) : null;
    }
    get offsetHeight() {
      return 400;
    }
    setAttribute(k, v) {
      this.attributes.set(k, String(v));
    }
    getAttribute(k) {
      return this.attributes.get(k) ?? null;
    }
    append(...nodes) {
      for (const n of nodes) {
        if (typeof n === "object" && n !== null) {
          n.parentElement = this;
          n.parentNode = this;
          this.children.push(n);
        }
      }
    }
    insertBefore(node, ref) {
      node.parentElement = this;
      node.parentNode = this;
      const idx = ref ? this.children.indexOf(ref) : -1;
      if (idx === -1) {
        this.children.push(node);
      } else {
        this.children.splice(idx, 0, node);
      }
    }
    replaceChildren(...nodes) {
      this.children = [];
      this.append(...nodes);
    }
    remove() {
      if (this.parentElement) {
        const idx = this.parentElement.children.indexOf(this);
        if (idx >= 0) {
          this.parentElement.children.splice(idx, 1);
        }
      }
      this.parentElement = null;
      this.parentNode = null;
      this.isConnected = false;
    }
    contains(target) {
      for (let cur = target; cur; cur = cur.parentElement) {
        if (cur === this) {
          return true;
        }
      }
      return false;
    }
    addEventListener() {}
    getBoundingClientRect() {
      return this.box;
    }
  }

  const prev = {
    Node: global.Node,
    Element: global.Element,
    document: global.document,
    window: global.window,
    getComputedStyle: global.getComputedStyle,
    ResizeObserver: global.ResizeObserver,
  };

  let pendingFrame = null;
  const docListeners = new Map();
  const winListeners = new Map();
  let ancestorStyleCalls = 0;

  try {
    global.Node = FakeNode;
    global.Element = FakeNode;
    global.ResizeObserver = undefined;
    global.document = {
      createElement: (tag) => new FakeNode(tag),
      addEventListener: (type, fn) => docListeners.set(type, fn),
    };
    global.window = {
      innerHeight: 900,
      requestAnimationFrame: (fn) => {
        pendingFrame = fn;
        return 1;
      },
      cancelAnimationFrame: () => {
        pendingFrame = null;
      },
      addEventListener: (type, fn) => winListeners.set(type, fn),
    };
    global.getComputedStyle = (node) => {
      if ((node && node.tagName !== "DIV") || node?.overflowY !== undefined) {
        if (node.attributes.get("class") !== "diff-summary-rows") {
          ancestorStyleCalls += 1;
        }
      }
      return {
        overflowY: node.overflowY ?? "visible",
        getPropertyValue: (prop) => (prop === "--ui-row-height" ? "24" : ""),
      };
    };

    const { mountSummaryTree } = await import(
      `${pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-summary.js")).href}?cache-test`
    );

    const files = Array.from({ length: 500 }, (_, i) => ({
      path: `src/f-${String(i).padStart(4, "0")}.js`,
      previous_path: null,
      status: "modified",
      additions: 2,
      deletions: 1,
      display: `src/f-${String(i).padStart(4, "0")}.js`,
      previous_display: null,
    }));

    const summary = mountSummaryTree({
      tree: sharedTree,
      files,
      id: "summary-cache-test",
      formatCount: (n) => String(n),
      changeLineNodes,
      chevron: () => null,
      jump() {},
    });

    // Build a realistic 4-level ancestor chain with `#preview-pane` clipping.
    const html = new FakeNode("html", "visible");
    const appBody = new FakeNode("body", "visible");
    const pane = new FakeNode("main", "auto");
    pane.box = { top: 50, bottom: 530 };
    const header = new FakeNode("div", "visible");
    html.append(appBody);
    appBody.append(pane);
    pane.append(header);
    header.append(summary.body);

    const list = summary.body.children[0];
    list.box = { top: 50, bottom: 50 + 501 * 24 };

    summary.setOpen(true);
    assert.ok(ancestorStyleCalls > 0, "initial paint resolves clipping ancestors once");
    assert.equal(summary.drawnRows(), 480 / 24 + 40, "clipped to pane height + overscan");

    // Reset counter and simulate 10 scroll frames on `#preview-pane`.
    ancestorStyleCalls = 0;
    const onScroll = docListeners.get("scroll");
    for (let step = 1; step <= 10; step += 1) {
      list.box = { top: 50 - step * 600, bottom: 50 - step * 600 + 501 * 24 };
      onScroll({ target: pane });
      assert.ok(pendingFrame, "scroll schedules an animation frame");
      const fn = pendingFrame;
      pendingFrame = null;
      fn();
    }
    assert.equal(ancestorStyleCalls, 0, "scrolling triggers zero ancestor getComputedStyle walks");

    // Window resize invalidates the cache so responsive overflow changes are picked up.
    const onResize = winListeners.get("resize");
    onResize();
    const fn = pendingFrame;
    pendingFrame = null;
    fn();
    assert.ok(ancestorStyleCalls > 0, "resize invalidates cached clipping ancestors");

    // Re-mounting under a new parent also invalidates the cache.
    ancestorStyleCalls = 0;
    const newPane = new FakeNode("section", "scroll");
    newPane.box = { top: 100, bottom: 340 };
    newPane.append(summary.body);
    list.box = { top: 100, bottom: 100 + 501 * 24 };
    onScroll({ target: newPane });
    const fn2 = pendingFrame;
    pendingFrame = null;
    fn2();
    assert.ok(ancestorStyleCalls > 0, "reparenting invalidates cached clipping ancestors");
    assert.equal(summary.drawnRows(), 240 / 24 + 40, "window updates to new scroller height");

    summary.dispose();
  } finally {
    global.Node = prev.Node;
    global.Element = prev.Element;
    global.document = prev.document;
    global.window = prev.window;
    global.getComputedStyle = prev.getComputedStyle;
    global.ResizeObserver = prev.ResizeObserver;
  }
}

async function main() {
  testStructuredTreeScrollCaching();
  await testInertTocScrollEfficiency();
  await testPullPageBinarySearchKeepPlace();
  await testDiffSummaryCachedScrollContainer();
  console.log("scroll-jank-fixes OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
