const { withOperationalRequests } = require("./operational-requests-fixture.js");
// A replacement list reaches the production controller and paint. Removing a focused
// element makes BODY active, as in a browser, so focus recovery has to happen after paint.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.attributes = new Map();
    this.dataset = {};
    this.style = { setProperty() {} };
    this.textContent = "";
    this.classList = { toggle() {} };
    this.listeners = new Map();
  }
  get firstElementChild() {
    return this.children[0] ?? null;
  }
  get nextElementSibling() {
    const siblings = this.parentNode?.children;
    return siblings?.[siblings.indexOf(this) + 1] ?? null;
  }
  get isConnected() {
    return this === document.body || !!this.parentNode?.isConnected;
  }
  get ownerDocument() {
    return globalThis.document;
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, value);
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  append(...nodes) {
    for (let node of nodes) {
      if (typeof node === "string") {
        node = Object.assign(new Element("text"), { textContent: node });
      }
      node.remove();
      node.parentNode = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const node of [...this.children]) {
      node.remove();
    }
    this.append(...nodes);
  }
  insertBefore(node, cursor) {
    node.remove();
    node.parentNode = this;
    this.children.splice(
      cursor === null ? this.children.length : this.children.indexOf(cursor),
      0,
      node,
    );
  }
  remove() {
    let active = document.activeElement;
    while (active !== null && active !== this) {
      active = active.parentNode;
    }
    if (active === this) {
      document.activeElement = document.body;
    }
    if (this.parentNode !== null) {
      this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1);
      this.parentNode = null;
    }
  }
  addEventListener(name, callback) {
    this.listeners.set(name, callback);
  }
  getBoundingClientRect() {
    return { top: 0, bottom: 700 };
  }
  focus() {
    document.activeElement = this;
  }
  scrollIntoView() {
    scrolled.push(this);
  }
  // A browser blurs an element that is hidden while it has focus.
  get hidden() {
    return this._hidden === true;
  }
  set hidden(value) {
    this._hidden = value === true || value === "";
    if (this._hidden && document.activeElement === this) {
      document.activeElement = document.body;
    }
  }
}
/** The elements scrolled into view, in order. @type {Element[]} */
const scrolled = [];
async function settle() {
  await new Promise((resolve) => setImmediate(resolve));
}
async function run() {
  globalThis.Element = Element;
  globalThis.document = { visibilityState: "visible", createElement: (tag) => new Element(tag) };
  globalThis.getComputedStyle = () => ({ getPropertyValue: () => "24px" });
  const { mountFileTree } = await import(
    pathToFileURL(
      path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github/pull-files-view.js"),
    ).href
  ).then(withOperationalRequests);
  const results = [];
  for (const scenario of [
    "survivor",
    "empty",
    "other focus",
    "windowed survivor",
    "windowed other focus",
    "retry",
    "retry other focus",
  ]) {
    const timers = new Map();
    globalThis.window = {
      setTimeout(callback, delay) {
        const id = Symbol();
        timers.set(id, { callback, delay });
        return id;
      },
      clearTimeout: (id) => timers.delete(id),
      requestAnimationFrame: () => 1,
      cancelAnimationFrame() {},
    };
    document.body = new Element("body");
    document.activeElement = document.body;
    // A pull request's item: its row owns the tree and its change line controls it.
    const parent = new Element("li"),
      owner = new Element("a"),
      changeLine = new Element("div"),
      elsewhere = new Element("button");
    owner.dataset.id = "owner";
    elsewhere.dataset.id = "elsewhere";
    document.body.append(parent, elsewhere);
    parent.append(owner, changeLine);
    let generation = 0;
    let reads = 0;
    let releaseRetry = null;
    const view = mountFileTree({
      decorateExternalLink:
        require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
      tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
      formatCount: (count) => count.toLocaleString("en-US"),
      number: 7,
      autoExpandFiles: 3000,
      current: null,
      shown: true,
      scrollRoot: document.body,
      chevron: () => null,
      changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
      href: (file) => `/${file}`,
      request: async (_method, route) => {
        if (scenario.startsWith("retry")) {
          if (reads++ === 0) {
            throw Error("initial read failed");
          }
          await new Promise((resolve) => {
            releaseRetry = resolve;
          });
        }
        const windowed = scenario.startsWith("windowed");
        const files =
          generation === 0
            ? windowed
              ? Array.from({ length: 300 }, (_, at) => `a${String(at).padStart(3, "0")}.py`)
              : ["a.py", "b.py"]
            : scenario === "empty"
              ? []
              : windowed
                ? ["a000.py"]
                : ["a.py"];
        const offset = Number(new URL(route, "http://example").searchParams.get("offset"));
        return {
          status: 200,
          etag: null,
          body: {
            state: "current",
            reason: null,
            number: 7,
            listed_from: "github",
            source: "https://github.com/octo/demo",
            generation: generation.toString(16).padStart(32, "0"),
            fetched_at: `2026-11-03T00:00:0${generation}Z`,
            reader: "gh:test",
            head: null,
            base: null,
            fresh_for_s: 60,
            refreshing: false,
            last_refresh: null,
            fetched: files.length,
            pages: 1,
            last_page: null,
            complete: true,
            capped: false,
            truncated: false,
            offset,
            limit: 3000,
            rows: files.slice(offset).map((file) => ({
              path: file,
              display: file,
              previous_path: null,
              previous_display: null,
              status: generation === 0 && /^a(?:000)?\.py$/.test(file) ? "unchanged" : "modified",
              additions: 1,
              deletions: 0,
            })),
          },
        };
      },
      formatTime: (value) => value,
      page: () => null,
      open() {},
      leave: () => owner.focus(),
      focusedIn() {},
    });
    view.attach(parent, owner, changeLine);
    view.controller.expand();
    await settle();
    if (scenario.startsWith("retry")) {
      const notice = view.group.children.find(
        (element) => element.getAttribute("class") === "github-pull-files-notice-host",
      );
      const button = notice.children[0].children.find((element) => element.tagName === "BUTTON");
      (scenario.endsWith("other focus") ? elsewhere : button).focus();
      button.listeners.get("click")();
      await settle();
      const expected = scenario.endsWith("other focus") ? elsewhere : owner;
      assert.equal(document.activeElement, expected, "Retry removal has a stable focus fallback");
      releaseRetry();
      await settle();
      assert.equal(
        document.activeElement,
        expected,
        "arriving files never steal the fallback focus",
      );
      view.dispose();
      continue;
    }
    const list = view.group.children.find(
      (element) => element.getAttribute("class") === "github-pull-files-rows",
    );
    const survivorId = scenario.startsWith("windowed") ? "a000.py" : "a.py";
    const survivor = list.children.find((element) => element.dataset.id === survivorId);
    assert.equal(survivor.children[0].attributes.get("data-file-status"), "unchanged");
    const selectedId = scenario.startsWith("windowed") ? "a250.py" : "b.py";
    view.controller.focused(selectedId);
    const selected = list.children.find((element) => element.dataset.id === selectedId);
    assert.ok(selected, "the anchor is retained outside the visible row window");
    (scenario.endsWith("other focus") ? elsewhere : selected).focus();
    generation = 1;
    // A replacement read past the rows held is read again from its start, except a list of
    // no files: it is the whole list from any offset, so it is taken where it was read
    // (review A1).
    for (const delay of scenario === "empty" ? [60000] : [60000, 0]) {
      const entry = [...timers].find(([, timer]) => timer.delay === delay);
      assert.ok(entry, "the replacement is read from its start");
      timers.delete(entry[0]);
      entry[1].callback();
      await settle();
    }
    if (scenario !== "empty") {
      const kept = list.children.find((element) => element.dataset.id === survivorId);
      assert.equal(kept, survivor, "status repaint retains the row element");
      assert.equal(
        kept.children[0].attributes.get("data-file-status"),
        "modified",
        "same M glyph must repaint its semantic status",
      );
    }
    const expected =
      scenario === "survivor"
        ? "a.py"
        : scenario === "windowed survivor"
          ? "a000.py"
          : scenario === "empty"
            ? "owner"
            : "elsewhere";
    assert.equal(document.activeElement.dataset.id, expected, scenario);
    results.push({ scenario, focus: expected });
    view.dispose();
  }
  await walkClaims(mountFileTree);
  await scrollAnchoringAndHighlights(mountFileTree);
  results.push({ scenario: "refreshing", paints: await refreshingPaint(mountFileTree) });
  results.push({
    scenario: "late page auto-updates",
    ...(await latePageAutoUpdate(mountFileTree)),
  });
  return results;
}

/**
 * A list's first page comes late into the expanded tree and draws; its second page comes a
 * second later with no user input and draws automatically in place, highlighting the newly
 * arrived row, preserving the reader's focus, and never rendering a manual offer button.
 *
 * @param {Function} mountFileTree
 */
async function latePageAutoUpdate(mountFileTree) {
  const realNow = Date.now;
  let now = 0;
  Date.now = () => now;
  const timers = new Map();
  const highlighted = [];
  let scrollAnchorCalls = 0;
  try {
    const liveSdk = require("./changed-files-tree-fixture.js").liveUpdateSdk();
    globalThis.window = {
      setTimeout(callback, delay) {
        const id = Symbol();
        timers.set(id, { callback, delay });
        return id;
      },
      clearTimeout: (id) => timers.delete(id),
      requestAnimationFrame: () => 1,
      cancelAnimationFrame() {},
      metabrowser: {
        highlightChange(element) {
          highlighted.push(element.dataset.id);
        },
        preserveScrollAnchor(scroller, readAnchor, mutate) {
          scrollAnchorCalls += 1;
          liveSdk.preserveScrollAnchor(scroller, readAnchor, mutate);
        },
      },
    };
    document.body = new Element("body");
    document.activeElement = document.body;
    const parent = new Element("li");
    const owner = new Element("a");
    const changeLine = new Element("div");
    owner.dataset.id = "owner";
    document.body.append(parent);
    parent.append(owner, changeLine);
    const reads = [];
    const view = mountFileTree({
      decorateExternalLink:
        require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
      tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
      formatCount: (count) => count.toLocaleString("en-US"),
      number: 7,
      autoExpandFiles: 3000,
      current: null,
      shown: true,
      scrollRoot: document.body,
      chevron: () => null,
      changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
      href: (file) => `/${file}`,
      request: () =>
        new Promise((resolve) => {
          reads.push(resolve);
        }),
      formatTime: (value) => value,
      page: () => null,
      open() {},
      leave: () => owner.focus(),
      focusedIn() {},
    });
    const page = (files, offset) => {
      const complete = offset > 0;
      return {
        status: 200,
        etag: null,
        body: {
          state: "current",
          reason: null,
          number: 7,
          listed_from: "github",
          source: "https://github.com/octo/demo",
          generation: "0".repeat(32),
          fetched_at: "2026-11-03T00:00:00Z",
          reader: "gh:test",
          head: null,
          base: null,
          fresh_for_s: 60,
          refreshing: !complete,
          last_refresh: null,
          fetched: offset + files.length,
          pages: complete ? 2 : 1,
          last_page: 2,
          complete,
          capped: false,
          truncated: false,
          offset,
          limit: 3000,
          rows: files.map((file) => ({
            path: file,
            display: file,
            previous_path: null,
            previous_display: null,
            status: "modified",
            additions: 1,
            deletions: 0,
          })),
        },
      };
    };
    view.attach(parent, owner, changeLine);
    view.controller.expand();
    await settle();
    now = 150;
    for (const [id, timer] of [...timers]) {
      timers.delete(id);
      timer.callback();
    }
    const line = view.group.children.find(
      (element) => element.getAttribute("class") === "github-pull-files-line",
    );
    const hasButton = () =>
      view.group.children.concat(line.children).some((each) => each.tagName === "BUTTON");
    const drawnNames = () =>
      view.group.children
        .find((element) => element.getAttribute("class") === "github-pull-files-rows")
        .children.map((row) => row.dataset.id);
    now = 2000;
    reads.shift()(page(["a.py", "b.py"], 0));
    await settle();
    const first = drawnNames();
    const firstRow = view.group.children
      .find((element) => element.getAttribute("class") === "github-pull-files-rows")
      .children.find((row) => row.dataset.id === "a.py");
    firstRow.focus();
    // Second page arrives 1 s later with no user input: draws automatically in place.
    now = 3000;
    for (const [id, timer] of [...timers]) {
      timers.delete(id);
      timer.callback();
    }
    await settle();
    reads.shift()(page(["c.py"], 2));
    await settle();
    assert.equal(hasButton(), false, "late page draws automatically without an offer button");
    const drawn = drawnNames();
    const focused = document.activeElement.dataset.id;
    view.dispose();
    return { first, drawn, focus: focused, highlighted, scrollAnchored: scrollAnchorCalls > 0 };
  } finally {
    Date.now = realNow;
  }
}

/**
 * A stale list whose rows are shown: while its refresh is asked for and while it runs, the
 * names breathe in one group marked busy, and nothing spins or says the list is stale; the
 * spinner is only for a list with no rows. The paint is the production view's.
 *
 * @param {Function} mountFileTree
 */
async function refreshingPaint(mountFileTree) {
  class Painted extends Element {
    constructor(tag) {
      super(tag);
      const classes = new Set();
      this.classes = classes;
      this.classList = {
        toggle(name, on) {
          const want = on ?? !classes.has(name);
          if (want) {
            classes.add(name);
          } else {
            classes.delete(name);
          }
          return want;
        },
        contains: (name) => classes.has(name),
      };
    }
    setAttribute(name, value) {
      super.setAttribute(name, value);
      if (name === "class") {
        for (const each of String(value).split(" ").filter(Boolean)) {
          this.classes.add(each);
        }
      }
    }
  }
  const timers = new Map();
  globalThis.window = {
    setTimeout(callback, delay) {
      const id = Symbol();
      timers.set(id, { callback, delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    requestAnimationFrame: () => 1,
    cancelAnimationFrame() {},
  };
  globalThis.document = {
    visibilityState: "visible",
    createElement: (tag) => new Painted(tag),
  };
  document.body = new Painted("body");
  document.activeElement = document.body;
  const parent = new Painted("li");
  const owner = new Painted("a");
  const changeLine = new Painted("div");
  document.body.append(parent);
  parent.append(owner, changeLine);
  const listing = (state, refreshing, rows) => ({
    state,
    reason: null,
    number: 7,
    listed_from: "github",
    source: "https://github.com/octo/demo",
    generation: "0".repeat(32),
    fetched_at: "2026-11-03T00:00:00Z",
    reader: "gh:test",
    head: null,
    base: null,
    fresh_for_s: 60,
    refreshing,
    last_refresh: null,
    fetched: 2,
    pages: 1,
    last_page: null,
    complete: true,
    capped: false,
    truncated: false,
    offset: 0,
    limit: 3000,
    rows: rows
      ? ["src/a.py", "src/b.py"].map((file) => ({
          path: file,
          display: file,
          previous_path: null,
          previous_display: null,
          status: "modified",
          additions: 1,
          deletions: 0,
        }))
      : [],
  });
  const reads = [listing("stale", false, true)];
  /** @type {(value: unknown) => void} */
  let answerAsk = () => {};
  const view = mountFileTree({
    decorateExternalLink: require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
    tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
    formatCount: (count) => count.toLocaleString("en-US"),
    number: 7,
    autoExpandFiles: 3000,
    current: null,
    shown: true,
    scrollRoot: document.body,
    chevron: () => null,
    changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
    href: (file) => `/${file}`,
    request: (method) =>
      method === "POST"
        ? new Promise((resolve) => {
            answerAsk = resolve;
          })
        : Promise.resolve({ status: 200, etag: null, body: reads.shift() }),
    formatTime: (value) => value,
    page: () => null,
    open() {},
    leave() {},
    focusedIn() {},
  });
  view.attach(parent, owner, changeLine);
  view.controller.expand();
  await settle();
  const [line, , list] = view.group.children;
  const [spinner] = line.children;
  const painted = () => {
    const names = list.children.flatMap((row) =>
      row.children.filter((part) => part.classes.has("github-pull-file-name")),
    );
    return {
      breathing: view.group.classes.has("mb-refreshing-group"),
      // The rows stay usable, so the group is never marked busy.
      busy: view.group.getAttribute("aria-busy"),
      spinner: !spinner.hidden,
      line: line.hidden ? null : line.textContent,
      names: names.map((name) => name.children.map((text) => text.textContent).join("")),
      namesBreathe: names.every((name) => name.classes.has("mb-refreshing-text")),
    };
  };
  const asked = painted();
  // A folder row ends with the line counts of its files, rolled up, in the shell's number
  // format, and says them to a screen reader (mb-epw2), as the shell's brief change line
  // paints them: each total but a zero one (mb-ox6a).
  const folder = list.children.find((row) => row.dataset.id === "src/");
  const stats = folder?.children.find((part) => part.classes.has("github-pull-file-stats"));
  /** @param {Painted} node @returns {string[]} */
  const sides = (node) =>
    node.className === "diff-stat-add" || node.className === "diff-stat-del"
      ? [node.textContent]
      : node.children.flatMap(sides);
  assert.deepEqual(
    stats === undefined ? null : sides(stats),
    ["+2"],
    "a folder row shows its files' line counts rolled up, a zero total left out",
  );
  assert.equal(folder?.getAttribute("aria-label"), "src, 2 files, 2 lines added");
  answerAsk({ status: 202, etag: null, body: { files: listing("stale", true, false) } });
  await settle();
  const running = painted();
  reads.push(listing("current", false, true));
  const poll = [...timers].find(([, timer]) => timer.delay === 1000);
  assert.ok(poll, "a running refresh is read again in a second");
  timers.delete(poll[0]);
  poll[1].callback();
  await settle();
  const settled = painted();
  view.dispose();
  return { asked, running, settled };
}

/**
 * The view tells the tree which files the route can address, so a walk claims it will settle
 * on Changes only where an address will confirm it.
 *
 * @param {Function} mountFileTree
 */
async function walkClaims(mountFileTree) {
  globalThis.window = {
    setTimeout: () => Symbol(),
    clearTimeout() {},
    requestAnimationFrame: () => 1,
    cancelAnimationFrame() {},
  };
  document.body = new Element("body");
  document.activeElement = document.body;
  const parent = new Element("li");
  const owner = new Element("a");
  const changeLine = new Element("div");
  document.body.append(parent);
  parent.append(owner, changeLine);
  const files = ["a.py", "b.py", "c\\d.py"];
  const claims = [];
  const view = mountFileTree({
    decorateExternalLink: require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
    tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
    formatCount: (count) => count.toLocaleString("en-US"),
    number: 7,
    autoExpandFiles: 3000,
    current: null,
    shown: true,
    scrollRoot: document.body,
    chevron: () => null,
    changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
    // As the route's encoder answers: no address for a segment with a backslash.
    href: (file) => (file.includes("\\") ? null : `/${file}`),
    request: async () => ({
      status: 200,
      etag: null,
      body: {
        state: "current",
        reason: null,
        number: 7,
        listed_from: "github",
        source: "https://github.com/octo/demo",
        generation: "0".repeat(32),
        fetched_at: "2026-11-03T00:00:00Z",
        reader: "gh:test",
        head: null,
        base: null,
        fresh_for_s: 60,
        refreshing: false,
        last_refresh: null,
        fetched: files.length,
        pages: 1,
        last_page: null,
        complete: true,
        capped: false,
        truncated: false,
        offset: 0,
        limit: 3000,
        rows: files.map((file) => ({
          path: file,
          display: file,
          previous_path: null,
          previous_display: null,
          status: "modified",
          additions: 1,
          deletions: 0,
        })),
      },
    }),
    formatTime: (value) => value,
    page: () => ({
      fileForPath: () => ({ kind: "file" }),
      showFile: (file, how) => {
        claims.push([file, how?.settling === true]);
        return { kind: "jumped" };
      },
    }),
    open() {},
    leave() {},
    focusedIn() {},
  });
  view.attach(parent, owner, changeLine);
  view.controller.expand();
  await settle();
  view.controller.focused("a.py");
  view.controller.move(1, { repeat: true });
  view.controller.move(1, { repeat: true });
  assert.deepEqual(claims, [
    ["b.py", true],
    ["c\\d.py", false],
  ]);
  view.dispose();
}

/**
 * Regression checks for A2 (0->N arrival, chrome height changes, >FILE_ROWS_OVERSCAN inserts),
 * A3 (folder toggle does not flash highlightChange), and B4 (deleted/renamed top anchor falls
 * back to next surviving visible row).
 *
 * @param {Function} mountFileTree
 */
async function scrollAnchoringAndHighlights(mountFileTree) {
  const ROW_H = 28;
  const CHROME_LINE_H = 24;
  const liveSdk = require("./changed-files-tree-fixture.js").liveUpdateSdk();
  const prevElement = globalThis.Element;
  const prevHTMLElement = globalThis.HTMLElement;
  const prevGetComputedStyle = globalThis.getComputedStyle;

  class GeoElement extends Element {
    constructor(tag) {
      super(tag);
      this.classes = new Set();
      this.classList = {
        toggle: (name, on) => {
          const want = on ?? !this.classes.has(name);
          if (want) {
            this.classes.add(name);
          } else {
            this.classes.delete(name);
          }
          return want;
        },
        contains: (name) => this.classes.has(name),
      };
    }
    setAttribute(name, value) {
      super.setAttribute(name, value);
      if (name === "class") {
        this.classes = new Set(String(value).split(" ").filter(Boolean));
      }
    }
    contains(other) {
      let cur = other;
      while (cur) {
        if (cur === this) {
          return true;
        }
        cur = cur.parentNode;
      }
      return false;
    }
  }

  const mkEnvelope = (files, generation, { complete = true, additions = 1 } = {}) => ({
    status: 200,
    body: {
      state: "current",
      reason: null,
      number: 7,
      listed_from: "github",
      source: "https://github.com/octo/demo",
      generation: String(generation).padStart(32, "0"),
      fetched_at: "2026-11-03T00:00:00Z",
      reader: "gh:test",
      head: `h${generation}`,
      base: "b0",
      fresh_for_s: 60,
      refreshing: !complete,
      last_refresh: null,
      fetched: files.length,
      pages: 1,
      last_page: complete ? null : 2,
      complete,
      capped: false,
      truncated: false,
      offset: 0,
      limit: 3000,
      rows: files.map((file) => ({
        path: file,
        display: file,
        previous_path: null,
        previous_display: null,
        status: "modified",
        additions: typeof additions === "function" ? additions(file) : additions,
        deletions: 0,
      })),
    },
  });

  try {
    // 1) A3: user-initiated folder expansion must NOT flash disclosed child rows, while a real
    // live refresh adding or updating files DOES flash only the new/changed visible rows.
    {
      const highlighted = [];
      const timers = new Map();
      globalThis.Element = GeoElement;
      globalThis.HTMLElement = GeoElement;
      globalThis.window = {
        setTimeout(callback, delay) {
          const id = Symbol();
          timers.set(id, { callback, delay });
          return id;
        },
        clearTimeout: (id) => timers.delete(id),
        requestAnimationFrame: () => 1,
        cancelAnimationFrame() {},
        metabrowser: {
          preserveScrollAnchor: liveSdk.preserveScrollAnchor,
          highlightChange(element) {
            highlighted.push(element.dataset.id);
          },
        },
      };
      globalThis.document = {
        visibilityState: "visible",
        createElement: (tag) => new GeoElement(tag),
      };
      document.body = new GeoElement("body");
      document.activeElement = document.body;
      const scroller = new GeoElement("div");
      scroller.scrollTop = 0;
      scroller.getBoundingClientRect = () => ({ top: 0, bottom: 400 });
      scroller.querySelectorAll = () => [];
      const parent = new GeoElement("li");
      const owner = new GeoElement("a");
      const changeLine = new GeoElement("div");
      scroller.append(parent);
      parent.append(owner, changeLine);
      document.body.append(scroller);

      let reply = mkEnvelope(["src/a.py", "src/b.py"], 1);
      const view = mountFileTree({
        decorateExternalLink:
          require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
        tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
        formatCount: (count) => count.toLocaleString("en-US"),
        changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
        chevron: () => new GeoElement("span"),
        scrollRoot: scroller,
        number: 7,
        autoExpandFiles: 0,
        href: (file) => `/pull/7/files/${file}`,
        request: async () => reply,
        formatTime: (value) => value,
        page: () => null,
        open() {},
        leave() {},
        focusedIn() {},
      });
      view.attach(parent, owner, changeLine);
      view.controller.expand();
      await settle();
      assert.deepEqual(highlighted, [], "A3: initial mount does not flash rows");

      // Expand folder "src/" by user action: disclosed children must NOT flash.
      view.controller.activate("src/");
      await settle();
      assert.deepEqual(highlighted, [], "A3: user folder expansion does not flash child rows");

      // Live refresh adds src/c.py and updates src/a.py stats: only those two flash (not src/b.py).
      reply = mkEnvelope(["src/a.py", "src/b.py", "src/c.py"], 2, {
        additions: (f) => (f === "src/a.py" ? 9 : 1),
      });
      for (const [id, timer] of [...timers]) {
        timers.delete(id);
        timer.callback();
      }
      await settle();
      assert.equal(highlighted.includes("src/c.py"), true, "A3: newly arrived file flashes");
      assert.equal(highlighted.includes("src/a.py"), true, "A3: stat-changed file flashes");
      assert.equal(highlighted.includes("src/b.py"), false, "A3: unchanged sibling does not flash");
      view.dispose();
    }

    // 2) A2 (0->N arrival + chrome height delta + >40-row insert) & B4 (deleted top anchor).
    {
      const timers = new Map();
      globalThis.Element = GeoElement;
      globalThis.HTMLElement = GeoElement;
      globalThis.getComputedStyle = () => ({ getPropertyValue: () => `${ROW_H}px` });
      globalThis.window = {
        setTimeout(callback, delay) {
          const id = Symbol();
          timers.set(id, { callback, delay });
          return id;
        },
        clearTimeout: (id) => timers.delete(id),
        requestAnimationFrame: () => 1,
        cancelAnimationFrame() {},
        metabrowser: {
          preserveScrollAnchor: liveSdk.preserveScrollAnchor,
          highlightChange() {},
        },
      };
      globalThis.document = {
        visibilityState: "visible",
        createElement: (tag) => new GeoElement(tag),
      };
      document.body = new GeoElement("body");
      document.activeElement = document.body;

      const scroller = new GeoElement("div");
      scroller.scrollTop = 0;
      const parent = new GeoElement("li");
      const owner = new GeoElement("a");
      owner.setAttribute("class", "github-pulls-row");
      const changeLine = new GeoElement("div");
      const siblingRow = new GeoElement("a");
      siblingRow.setAttribute("class", "github-pulls-row");
      siblingRow.dataset.id = "sibling-row";
      parent.append(owner, changeLine);
      scroller.append(parent, siblingRow);
      document.body.append(scroller);

      const reads = [];
      const view = mountFileTree({
        decorateExternalLink:
          require("./sdk-ref-fixture.js").refHelpers(document).decorateExternalLink,
        tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
        formatCount: (count) => count.toLocaleString("en-US"),
        changeLineNodes: require("./changed-files-tree-fixture.js").shellPainters().changeLineNodes,
        chevron: () => new GeoElement("span"),
        scrollRoot: scroller,
        number: 7,
        autoExpandFiles: 500,
        href: (file) => `/pull/7/files/${file}`,
        request: () => new Promise((resolve) => reads.push(resolve)),
        formatTime: (value) => value,
        page: () => null,
        open() {},
        leave() {},
        focusedIn() {},
      });
      view.attach(parent, owner, changeLine);

      const lineEl = view.group.children.find((el) => el.classes.has("github-pull-files-line"));
      const rowsEl = view.group.children.find((el) => el.classes.has("github-pull-files-rows"));

      const chromeHeight = () =>
        view.group.classes.has("tree-children-collapsed") || lineEl.hidden ? 0 : CHROME_LINE_H;
      const rowsHeight = () =>
        view.group.classes.has("tree-children-collapsed")
          ? 0
          : Number.parseFloat(rowsEl.style.height || "0") || 0;
      const listDocTop = () => 40 + chromeHeight();

      scroller.getBoundingClientRect = () => ({ top: 0, bottom: 280 });
      owner.getBoundingClientRect = () => ({
        top: 0 - scroller.scrollTop,
        bottom: 40 - scroller.scrollTop,
      });
      rowsEl.getBoundingClientRect = () => ({
        top: listDocTop() - scroller.scrollTop,
        bottom: listDocTop() + rowsHeight() - scroller.scrollTop,
      });
      siblingRow.getBoundingClientRect = () => ({
        top: listDocTop() + rowsHeight() - scroller.scrollTop,
        bottom: listDocTop() + rowsHeight() + 40 - scroller.scrollTop,
      });

      const attachRowRects = () => {
        for (const row of rowsEl.children) {
          row.getBoundingClientRect = () => {
            if (view.group.classes.has("tree-children-collapsed")) {
              return { top: 0, bottom: 0 };
            }
            const y = listDocTop() + (Number.parseFloat(row.style.top || "0") || 0);
            return { top: y - scroller.scrollTop, bottom: y + ROW_H - scroller.scrollTop };
          };
        }
      };
      const origInsertBefore = rowsEl.insertBefore.bind(rowsEl);
      rowsEl.insertBefore = (child, before) => {
        const res = origInsertBefore(child, before);
        attachRowRects();
        return res;
      };
      scroller.querySelectorAll = () => {
        attachRowRects();
        return [owner, ...rowsEl.children, siblingRow];
      };

      // Expand tree; open timer expires showing loading line (0 rows).
      view.controller.expand();
      await settle();
      for (const [id, timer] of [...timers]) {
        timers.delete(id);
        timer.callback();
      }
      await settle();

      // Reader scrolls down to sibling PR row below the loading tree.
      scroller.scrollTop = 64;
      const siblingTopBefore0toN = siblingRow.getBoundingClientRect().top;
      // First page arrives (0 -> 20 files, and loading line hides: +20*28 - 24 = +536px).
      const initial20 = Array.from({ length: 20 }, (_, i) => `f${String(i).padStart(2, "0")}.py`);
      reads.shift()(mkEnvelope(initial20, 1, { complete: true }));
      await settle();
      assert.equal(
        siblingRow.getBoundingClientRect().top,
        siblingTopBefore0toN,
        "A2: 0->N first-page arrival + chrome height change keeps sibling row stationary",
      );

      // A2 >40-row (FILE_ROWS_OVERSCAN) insertion inside the same tree:
      // Scroll to f10.py inside the 20-file tree, then insert 60 files above it.
      scroller.scrollTop = listDocTop() + 10 * ROW_H;
      const f10Before = rowsEl.children.find((r) => r.dataset.id === "f10.py");
      assert.ok(f10Before, "f10.py mounted before large insert");
      const f10TopBefore = f10Before.getBoundingClientRect().top;
      for (const [id, timer] of [...timers]) {
        timers.delete(id);
        timer.callback();
      }
      await settle();
      const prefix60 = Array.from({ length: 60 }, (_, i) => `a${String(i).padStart(2, "0")}.py`);
      reads.shift()(mkEnvelope([...prefix60, ...initial20], 2));
      await settle();
      const f10After = rowsEl.children.find((r) => r.dataset.id === "f10.py");
      assert.ok(f10After, "A2: f10.py remains mounted in re-painted window after >40-row insert");
      assert.equal(
        f10After.getBoundingClientRect().top,
        f10TopBefore,
        "A2: >40-row insertion above visible anchor keeps anchor stationary",
      );

      // B4: deleting the single first visible row (f10.py) while inserting 5 rows above it
      // falls back to the next surviving visible row (f11.py) and adjusts scrollTop by +4*ROW_H.
      const topBeforeDelete = scroller.scrollTop;
      const f11Before = rowsEl.children.find((r) => r.dataset.id === "f11.py");
      assert.ok(f11Before, "f11.py mounted before anchor deletion");
      const f11TopBefore = f11Before.getBoundingClientRect().top;
      for (const [id, timer] of [...timers]) {
        timers.delete(id);
        timer.callback();
      }
      await settle();
      const extra5 = Array.from({ length: 5 }, (_, i) => `00_${i}.py`);
      const withoutF10 = [...extra5, ...prefix60, ...initial20.filter((f) => f !== "f10.py")];
      reads.shift()(mkEnvelope(withoutF10, 3));
      await settle();
      assert.equal(
        scroller.scrollTop,
        topBeforeDelete + 4 * ROW_H,
        "B4: deleting top anchor row shifts scrollTop by net surviving delta (+4 rows)",
      );
      const f11After = rowsEl.children.find((r) => r.dataset.id === "f11.py");
      assert.equal(
        f11After.getBoundingClientRect().top,
        f11TopBefore,
        "B4: surviving row f11.py stays stationary when f10.py is deleted",
      );
      view.dispose();
    }
  } finally {
    globalThis.Element = prevElement;
    if (prevHTMLElement === undefined) {
      delete globalThis.HTMLElement;
    } else {
      globalThis.HTMLElement = prevHTMLElement;
    }
    globalThis.getComputedStyle = prevGetComputedStyle;
  }
}
run()
  .then((result) => process.stdout.write(`${JSON.stringify(result)}\n`))
  .catch((error) => {
    process.stderr.write(`${error.stack}\n`);
    process.exitCode = 1;
  });
