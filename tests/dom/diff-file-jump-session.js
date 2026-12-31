// Browserless session: going to a file of a large diff, through the production browser code.
//
// builtin_plugins/diff/diff-view.js loads whole, as the plugin loads it, and mounts a comparison of ten files, eight of them deferred, into a small element tree that
// lays itself out: a bar's height, a body's height from the rows it holds or the height it
// reserves, one after another, in a pane with a scroll position. Time, frames and the browser's
// IntersectionObserver are driven by the steps. Each step prints what the jump answered, the
// file at the top of the pane, what was asked of the server, and how far the jump's file is from
// the pane's top, which is the drift the reader would see.
//
// It asserts, and so prints nothing for, the same budgets at each step of a held key: requests
// in flight, one file per frame, and the target's place.
//
// Then a first page of ready files, as a comparison's first page or a folder's commit sends
// them: the mount draws the files within the pane and one screen more, and holds the rest
// with their answers, drawn one a frame when reached or gone to and never asked for. The
// pane measures what a bar and a row take from the same layout, as a browser lays them out.

const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

const BAR_PX = 30;
const ROW_PX = 20;
const PANE_PX = 400;
const PANE_WIDTH_PX = 800;

let clock = 1000;
let geometryReads = 0;
const timers = [];
const frames = [];

function runDue() {
  for (;;) {
    const due = timers.filter((timer) => timer.at <= clock).sort((a, b) => a.at - b.at)[0];
    if (!due) {
      return;
    }
    timers.splice(timers.indexOf(due), 1);
    due.callback();
  }
}

const nextTask = () => new Promise((resolve) => setImmediate(resolve));

class LaidOutElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.className = "";
    this.textContent = "";
    this.innerHTML = "";
    this.dataset = {};
    this.hidden = false;
    this.style = {
      setProperty(name, value) {
        this[name] = value;
      },
      removeProperty(name) {
        delete this[name];
      },
    };
    this.children = [];
    this.parentNode = null;
    this.attributes = new Map();
    this.listeners = new Map();
    const owner = this;
    this.classList = {
      contains: (name) => owner.className.split(" ").includes(name),
      add(...names) {
        for (const name of names) {
          this.toggle(name, true);
        }
      },
      toggle(name, force) {
        const names = new Set(owner.className.split(" ").filter(Boolean));
        const want = force === undefined ? !names.has(name) : force;
        if (want) {
          names.add(name);
        } else {
          names.delete(name);
        }
        owner.className = [...names].join(" ");
        return want;
      },
    };
  }

  /** Text appended as a string, as `Element.append` takes it, is a text node of its own. */
  append(...nodes) {
    for (const given of nodes) {
      const node = typeof given === "string" ? new LaidOutElement("#text") : given;
      if (typeof given === "string") {
        node.textContent = given;
      }
      node.remove();
      node.parentNode = this;
      this.children.push(node);
    }
  }

  replaceChildren(...nodes) {
    for (const child of this.children) {
      child.parentNode = null;
    }
    this.children = [];
    this.textContent = "";
    this.append(...nodes);
  }

  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
      this.parentNode = null;
    }
  }

  contains(node) {
    for (let at = node; at; at = at.parentNode) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  addEventListener(type, handler, options) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), handler]);
    options?.signal?.addEventListener("abort", () => this.removeEventListener(type, handler));
  }

  removeEventListener(type, handler) {
    this.listeners.set(
      type,
      (this.listeners.get(type) ?? []).filter((candidate) => candidate !== handler),
    );
  }

  dispatch(type, fields = {}) {
    for (const handler of this.listeners.get(type) ?? []) {
      handler({ type, target: this, ...fields });
    }
  }

  closest(selector) {
    for (let node = this; node; node = node.parentNode) {
      if (
        selector === "[data-kpress-viewport]"
          ? node.isPane
          : node.classList.contains(selector.slice(1))
      ) {
        return node;
      }
    }
    return null;
  }

  querySelector(selector) {
    return this.find(selector.slice(1))[0] ?? null;
  }

  *walk() {
    yield this;
    for (const child of this.children) {
      yield* child.walk();
    }
  }

  find(className) {
    return [...this.walk()].filter((node) => node.classList.contains(className));
  }

  /** This element's own height in the fixture's layout. */
  layoutHeight() {
    if (this.hidden) {
      return 0;
    }
    if (this.tagName === "H1") {
      return 3 * ROW_PX;
    }
    if (this.classList.contains("diff-hydration-failure")) {
      return ROW_PX;
    }
    if (this.classList.contains("diff-end-spacer")) {
      return Number.parseFloat(this.style.height ?? "0") || 0;
    }
    if (this.classList.contains("diff-file-bar")) {
      return BAR_PX;
    }
    if (this.classList.contains("diff-split-row") || this.classList.contains("diff-line")) {
      return ROW_PX;
    }
    const collapsed = this.classList.contains("diff-file-body-collapsed");
    const content = collapsed
      ? 0
      : this.children.reduce((total, child) => total + child.layoutHeight(), 0);
    // Inline minima win over height: 0; the stylesheet can override a reservation
    // supplied through its custom property when the body is collapsed.
    // The session uses one logical row pitch for each kind; the browser/CSS
    // control measures their different token-based heights. Read every coefficient.
    const reservation =
      this.style.minHeight || (!collapsed && this.style["--diff-reserved-height"]) || "";
    const reservedRows = [
      ...reservation.matchAll(/(\d+) \* var\(--diff-(?:code|header|fold|notice)-row-height\)/g),
    ].reduce((sum, match) => sum + Number(match[1]), 0);
    return Math.max(content, reservedRows * ROW_PX);
  }

  getBoundingClientRect() {
    geometryReads += 1;
    const pane = this.closest("[data-kpress-viewport]");
    if (this === pane) {
      return { top: 0, bottom: PANE_PX, height: PANE_PX, width: PANE_WIDTH_PX };
    }
    if (pane === null || !pane.laidOut) {
      // Not in a pane that lays itself out: no box, as a container with none has in a browser.
      return { top: 0, bottom: 0, height: 0, width: 0 };
    }
    let top = -pane.scrollTop;
    for (let node = this; node.parentNode; node = node.parentNode) {
      for (const sibling of node.parentNode.children) {
        if (sibling === node) {
          break;
        }
        top += sibling.layoutHeight();
      }
    }
    const height = this.layoutHeight();
    return { top, bottom: top + height, height, width: PANE_WIDTH_PX };
  }
}

class ScriptedObserver {
  static all = [];

  constructor(callback, options) {
    this.callback = callback;
    this.root = options?.root ?? null;
    const margins = (options?.rootMargin ?? "0px 0px 0px 0px").split(" ");
    this.behind = Number.parseInt(margins[0] ?? "0", 10);
    this.ahead = Number.parseInt(margins[2] ?? "0", 10);
    this.observed = new Set();
    this.shown = new Set();
    ScriptedObserver.all.push(this);
  }

  observe(target) {
    this.observed.add(target);
  }

  unobserve(target) {
    this.observed.delete(target);
    this.shown.delete(target);
  }

  disconnect() {
    this.observed.clear();
    this.shown.clear();
  }

  /** What the browser does after layout: report the sections that crossed the pane's edges. */
  report(pane) {
    const entries = [];
    const top = this.root === pane ? -this.behind : 0;
    const bottom = this.root === pane ? PANE_PX + this.ahead : PANE_PX;
    for (const target of this.observed) {
      const rect = target.getBoundingClientRect();
      const isIntersecting = rect.height > 0 && rect.bottom > top && rect.top < bottom;
      if (isIntersecting !== this.shown.has(target)) {
        entries.push({ target, isIntersecting });
        if (isIntersecting) {
          this.shown.add(target);
        } else {
          this.shown.delete(target);
        }
      }
    }
    if (entries.length > 0) {
      this.callback(entries, this);
    }
    return pane;
  }
}

class WidthObserver {
  static all = [];
  constructor(callback) {
    this.callback = callback;
    WidthObserver.all.push(this);
  }
  observe(target) {
    this.target = target;
  }
  unobserve() {
    this.target = null;
  }
  disconnect() {
    this.target = null;
  }
  report(width) {
    if (this.target) {
      this.callback([{ contentRect: { width } }]);
    }
  }
}

function side(name) {
  return { path: name, entry_type: "file", mode: "100644", content: { kind: "empty" } };
}

function change(id, name, overrides = {}) {
  return {
    id,
    kind: "modified",
    old: side(name),
    new: side(name),
    binary: false,
    availability: "deferred",
    additions: 2,
    deletions: 1,
    ...overrides,
  };
}

function patchOf(id, rows) {
  const lines = Array.from({ length: rows }, (_, index) => ({ op: "add", text: `${id} ${index}` }));
  return {
    file_id: id,
    truncated: false,
    hunks: [{ old_start: 0, old_count: 0, new_start: 1, new_count: rows, lines }],
  };
}

function comparison() {
  const files = [
    change("f1", "first.py", { availability: "ready" }),
    change("f2", "gone.bin", {
      availability: "binary",
      binary: true,
      additions: null,
      deletions: null,
    }),
    change("f3", "src/a.py"),
    change("f4", "src/moved.py", { kind: "renamed", old: side("src/was.py"), similarity: 90 }),
    change("f5", "src/gone.py", { kind: "deleted", new: undefined, additions: 0, deletions: 3 }),
    change("f6", "src/f.py"),
    change("f7", "src/g.py"),
    change("f8", "src/h.py"),
    change("f9", "src/i.py"),
    change("f10", "src/last.py"),
  ];
  for (const file of files) {
    if (file.new === undefined) {
      delete file.new;
    }
  }
  return {
    schema: "file-diff-v1",
    schema_version: 1,
    resolved: {
      comparison_id: "session",
      source: { name: "session" },
      kind: "content",
      base_policy: "merge_base",
      left: { kind: "commit" },
      right: { kind: "commit" },
      options: { context: 3, rename_detection: true, rename_similarity: 50 },
    },
    manifest: {
      files,
      totals: { files: files.length, additions: 16, deletions: 10, exact: true },
      truncated: false,
    },
    patches: { f1: patchOf("f1", 3) },
    __revision: "left...right",
  };
}

/**
 * A first page of *ready* files of *rows* added lines each, every one's answer in the document,
 * as a comparison's first page or a folder's commit sends them, and *deferred* files after them.
 */
function readyComparison(ready, rows, deferred) {
  const document_ = comparison();
  const files = [
    ...Array.from({ length: ready }, (_, index) =>
      change(`r${index + 1}`, `r${index + 1}.py`, {
        availability: "ready",
        additions: rows,
        deletions: 0,
      }),
    ),
    ...Array.from({ length: deferred }, (_, index) => change(`d${index + 1}`, `d${index + 1}.py`)),
  ];
  document_.manifest = {
    files,
    totals: { files: files.length, additions: ready * rows, deletions: 0, exact: true },
    truncated: false,
  };
  document_.patches = Object.fromEntries(
    files
      .filter((file) => file.availability === "ready")
      .map((file) => [file.id, patchOf(file.id, rows)]),
  );
  return document_;
}

function pathOf(section) {
  return section.find("diff-file-path")[0].textContent;
}

/** The files whose rows are in the page, in order. */
function drawnFiles(page) {
  return page.pane
    .find("diff-file")
    .filter((section) => section.find("diff-split-row").length > 0)
    .map(pathOf);
}

async function main() {
  globalThis.document = {
    createElement: (tag) => new LaidOutElement(tag),
    addEventListener() {},
    removeEventListener() {},
  };
  globalThis.IntersectionObserver = ScriptedObserver;
  globalThis.requestAnimationFrame = (callback) => {
    frames.push(callback);
    return callback;
  };
  globalThis.cancelAnimationFrame = (handle) => {
    const at = frames.indexOf(handle);
    if (at >= 0) {
      frames.splice(at, 1);
    }
  };
  const realSetTimeout = globalThis.setTimeout;
  const realClearTimeout = globalThis.clearTimeout;
  globalThis.setTimeout = (callback, delay = 0) => {
    const timer = { callback, at: clock + delay };
    timers.push(timer);
    return timer;
  };
  globalThis.clearTimeout = (timer) => {
    const at = timers.indexOf(timer);
    if (at >= 0) {
      timers.splice(at, 1);
    }
  };
  const realNow = Date.now;
  Date.now = () => clock;

  const view = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/diff-view.js")).href
  );

  /** The loader is the plugin's, one per page, so one page's requests are on at a time. */
  let open = null;

  function mount(
    document_ = comparison(),
    { laidOut = true, observeWidth = false, heading = false } = {},
  ) {
    globalThis.ResizeObserver = observeWidth ? WidthObserver : undefined;
    globalThis.getComputedStyle = observeWidth ? () => ({ fontSize: "14px" }) : undefined;
    let changeLayout = null;
    open?.handle.dispose();
    const pane = new LaidOutElement("div");
    pane.isPane = true;
    pane.laidOut = laidOut;
    pane.scrollTop = 0;
    pane.clientHeight = PANE_PX;
    pane.getBoundingClientRect = () => ({ top: 0, bottom: PANE_PX, height: PANE_PX });
    if (heading) {
      pane.append(new LaidOutElement("h1"));
    }
    // The window a key press reaches, which the view listens to through the pane's document.
    const window_ = new LaidOutElement("window");
    pane.ownerDocument = { defaultView: window_ };
    const requests = [];
    view.setChangeLoader((_revision, file, options) => {
      const request = { file, signal: options?.signal, answered: false };
      request.promise = new Promise((resolve, reject) => {
        request.resolve = resolve;
        request.reject = reject;
        options?.signal?.addEventListener("abort", () =>
          reject(new DOMException("gone", "AbortError")),
        );
      });
      requests.push(request);
      return request.promise;
    });
    const handle = view.mountDiffView(pane, document_, {
      highlightSyntax: async () => null,
      isLargeTextPreview: () => true,
      langForPath: () => "",
      ...require("./changed-files-tree-fixture.js").shellPainters(),
      filterControls: {
        groupHtml: () => "",
        bind(control, options) {
          // The layout control's own binding; Diff | Current binds its own chooser.
          if (control.classList.contains("diff-layout-control")) {
            changeLayout = (layout) => options.onChange("diff-layout", layout, "one");
          }
          return () => {};
        },
      },
    });
    const observer = ScriptedObserver.all.at(-1);
    const sectionOf = (file) =>
      pane
        .find("diff-file")
        .find((section) => section.find("diff-file-path")[0].textContent.endsWith(file));
    open = {
      pane,
      changeLayout: (layout) => changeLayout(layout),
      resize: (width) => WidthObserver.all.at(-1).report(width),
      window: window_,
      handle,
      requests,
      observer,
      sectionOf,
      inFlight: () => requests.filter((r) => !r.answered && !r.signal.aborted),
      /** One browser turn: layout reports, a frame runs, and promises settle. */
      async turn() {
        observer.report(pane);
        await nextTask();
        runDue();
        const running = frames.splice(0);
        for (const frame of running) {
          frame(clock);
        }
        observer.report(pane);
        await nextTask();
        return running.length;
      },
      answer(file, rows = 3) {
        const request = requests.find((r) => r.file === file && !r.answered && !r.signal.aborted);
        assert(request, `no live request for ${file}`);
        request.answered = true;
        const { __revision: _revision, ...document_ } = comparison();
        const only = document_.manifest.files.find((f) => (f.new ?? f.old).path === file);
        request.resolve({
          ...document_,
          manifest: {
            files: [{ ...only, availability: "ready" }],
            totals: { files: 1, additions: 2, deletions: 1, exact: true },
            truncated: false,
          },
          patches: { [only.id]: patchOf(only.id, rows) },
        });
      },
      refuse(file) {
        const request = requests.find((r) => r.file === file && !r.answered && !r.signal.aborted);
        request.answered = true;
        request.reject(new Error("refused"));
      },
      /** An answer whose patch is whatever the step says, malformed included. */
      answerWith(file, patch) {
        const request = requests.find((r) => r.file === file && !r.answered && !r.signal.aborted);
        assert(request, `no live request for ${file}`);
        request.answered = true;
        const { __revision: _revision, ...document_ } = comparison();
        const only = document_.manifest.files.find((f) => (f.new ?? f.old).path === file);
        request.resolve({
          ...document_,
          manifest: {
            files: [{ ...only, availability: "ready" }],
            totals: { files: 1, additions: 2, deletions: 1, exact: true },
            truncated: false,
          },
          patches: { [only.id]: { ...patch, file_id: only.id } },
        });
      },
      line(jump) {
        const failure = pane.find("diff-hydration-failure")[0];
        return {
          answer: jump && { ...jump, lines: undefined },
          atTop: this.topFile(),
          asked: requests.map(
            (r) => `${r.file}${r.signal.aborted ? " (cancelled)" : r.answered ? "" : " (waiting)"}`,
          ),
          ...(failure?.hidden === false ? { failure: failure.textContent } : {}),
        };
      },
      topFile() {
        const sections = pane.find("diff-file");
        const top = sections.find((section) => section.getBoundingClientRect().bottom > 0);
        return top ? top.find("diff-file-path")[0].textContent : null;
      },
    };
    return open;
  }

  const steps = [];
  const say = (name, page, jump, extra = {}) =>
    steps.push({ step: name, ...(page ? page.line(jump) : {}), ...extra });

  /**
   * The scheduler alone, under scripted loads and frames, for the sequences a page cannot
   * time: a request's late rejection, an answer in hand, a render that throws.
   */
  function schedulerUnderScript({ throwOn = null } = {}) {
    const loads = [];
    const log = [];
    const pendingFrames = [];
    const scheduler = view.createHydrationScheduler({
      load(id, signal) {
        const load = { id, signal };
        load.promise = new Promise((resolve, reject) => {
          load.resolve = resolve;
          load.reject = reject;
        });
        loads.push(load);
        return load.promise;
      },
      render(id) {
        if (id === throwOn) {
          throw new Error(`render of ${id} threw`);
        }
        log.push(`render ${id}`);
        return "painted";
      },
      fail: (id) => log.push(`fail ${id}`),
      abandon: () => {},
      frame: (callback) => pendingFrames.push(callback) && callback,
      cancelFrame(handle) {
        const at = pendingFrames.indexOf(handle);
        if (at >= 0) {
          pendingFrames.splice(at, 1);
        }
      },
      after: () => null,
      cancelAfter: () => {},
      now: () => clock,
    });
    const run = () => {
      for (const frame of pendingFrames.splice(0)) {
        frame();
      }
    };
    return { scheduler, loads, log, run };
  }

  // The lookahead expands the nested scroll pane. A file below the fold can start
  // while a long ready file fills the pane, and a jump still takes the single slot.
  const ahead = mount(readyComparison(1, 24, 5));
  assert(ahead.observer.root === ahead.pane, "lookahead used the document viewport");
  const firstDeferredTop = ahead.sectionOf("d1.py").getBoundingClientRect().top;
  assert(
    firstDeferredTop > PANE_PX && firstDeferredTop < PANE_PX + ahead.observer.ahead,
    "fixture needs the first deferred file just below the fold",
  );
  await ahead.turn();
  assert(
    ahead
      .inFlight()
      .map((request) => request.file)
      .join() === "d1.py",
  );
  assert(ahead.pane.find("diff-hydration-failure")[0].hidden === true);
  say("the nested scroll pane prepares one file below the fold", ahead, undefined, {
    pixelsBelowFold: firstDeferredTop - PANE_PX,
  });
  const aheadJump = ahead.handle.scrollToFile("d5.py");
  assert(ahead.requests[0].signal.aborted, "a jump did not cancel lookahead");
  assert(
    ahead
      .inFlight()
      .map((request) => request.file)
      .join() === "d5.py",
  );
  const jumpProgress = ahead.sectionOf("d5.py").find("diff-progress")[0];
  assert(jumpProgress?.classList.contains("mb-delayed-loading"), "missing delayed file spinner");
  say("a file jump takes the one request slot from lookahead", ahead, aheadJump);
  ahead.handle.dispose();
  assert((await aheadJump.lines) === "superseded");

  // A failure notice changes height above the files. Keep the heading at the
  // pane top, but compensate when the reader is already inside a file.
  for (const insideFile of [false, true]) {
    const reading = mount(readyComparison(1, 24, 5), { heading: true });
    const first = reading.sectionOf("r1.py");
    reading.pane.scrollTop = insideFile ? 5 * ROW_PX : 0;
    const firstTop = first.getBoundingClientRect().top;
    await reading.turn();
    const realError = console.error;
    console.error = () => {};
    try {
      reading.refuse("d1.py");
      await reading.turn();
    } finally {
      console.error = realError;
    }
    const expectedTop = insideFile ? firstTop : firstTop + ROW_PX;
    assert(first.getBoundingClientRect().top === expectedTop, "failure moved the reader's place");
    assert(reading.pane.scrollTop === (insideFile ? 6 * ROW_PX : 0));
    say(
      insideFile
        ? "a lookahead failure keeps the current file in place"
        : "a lookahead failure keeps the heading in place",
      reading,
    );
  }

  // A large patch can displace the next observed file before the observer reports.
  const growth = mount();
  await growth.turn();
  const next = growth.sectionOf("src/moved.py");
  const bottom = PANE_PX + growth.observer.ahead;
  assert(next.getBoundingClientRect().top < bottom, "fixture needs an initial nearby file");
  growth.answerWith("src/a.py", {
    truncated: false,
    hunks: [
      {
        old_start: 1,
        old_count: 80,
        new_start: 1,
        new_count: 80,
        lines: Array.from({ length: 80 }, (_, index) => ({
          op: "context",
          text: `ctx ${index}`,
        })),
      },
    ],
  });
  await growth.turn();
  assert(next.getBoundingClientRect().top > bottom, "the patch did not push the next file away");
  await growth.turn();
  assert(growth.requests.length === 1, "a stale lookahead started another request");
  say("a growing patch removes a distant file before the next request", growth);

  // ── A path, in every shape a list can give it ─────────────────
  const paths = mount();
  await paths.turn();
  say("mounted: the first file's lines, with the nearest deferred file requested", paths);
  const fromRename = paths.handle.fileForPath("src/moved.py");
  const fromOld = paths.handle.fileForPath("src/was.py");
  const fromDeleted = paths.handle.fileForPath("src/gone.py");
  const fromElsewhere = paths.handle.fileForPath("only/on/github.py");
  steps.push({
    step: "fileForPath: a rename's new path, its old path, a deleted file's, and one it lacks",
    answers: [fromRename, fromOld, fromDeleted, fromElsewhere],
  });
  // The section a path names and the path a section is known by, with which a pull
  // request's page keeps a reader's place in its file across two comparisons (A4 of review
  // A on #745): a rename by either path, known by its new one; a deleted file by its old
  // one; nothing for a path or an element the comparison lacks.
  const renamedSection = paths.handle.sectionForPath("src/moved.py");
  const deletedSection = paths.handle.sectionForPath("src/gone.py");
  assert(
    renamedSection !== null &&
      renamedSection === paths.sectionOf("src/moved.py") &&
      paths.handle.sectionForPath("src/was.py") === renamedSection &&
      paths.handle.pathForSection(renamedSection) === "src/moved.py" &&
      deletedSection !== null &&
      deletedSection === paths.sectionOf("src/gone.py") &&
      paths.handle.pathForSection(deletedSection) === "src/gone.py" &&
      paths.handle.sectionForPath("only/on/github.py") === null &&
      paths.handle.pathForSection(paths.pane) === null,
    "a section is found by its file's paths and names its file",
  );

  const absent = paths.handle.scrollToFile("only/on/github.py");
  const topBefore = paths.pane.scrollTop;
  say("a path this comparison does not hold is an answer, and nothing moves", paths, absent, {
    moved: paths.pane.scrollTop !== topBefore,
  });
  const truncated = comparison();
  truncated.manifest.truncated = true;
  truncated.manifest.cursor = "manifest-cap";
  const capped = mount(truncated);
  // Mounting another comparison disposed the view above, which then answers neither.
  assert(
    paths.handle.sectionForPath("src/moved.py") === null &&
      paths.handle.pathForSection(renamedSection) === null,
    "a disposed view still names its sections",
  );
  const pastCap = capped.handle.scrollToFile("past/the/cap.py");
  const truncation = capped.pane
    .find("diff-availability")
    .find((notice) => notice.textContent.startsWith("Some changed files are omitted"));
  assert(truncation, "missing comparison truncation notice");
  say("the same in a list that stopped at its bound says so", capped, pastCap, {
    warning: truncation.textContent,
  });
  capped.handle.dispose();

  // ── One jump ──────────────────────────────────────────────────
  const one = mount();
  await one.turn();
  clock += 1000;
  const jump = one.handle.scrollToFile("src/h.py");
  say("a jump after a quiet moment: at the top at once, and asked for at once", one, jump, {
    targetTop: one.sectionOf("src/h.py").getBoundingClientRect().top,
  });
  assert(one.inFlight().length === 1, "a jump asked for more than its file");
  one.answer("src/h.py", 3);
  await nextTask();
  const framesRun = await one.turn();
  assert(framesRun >= 1, "the answer was not rendered in a frame");
  assert((await jump.lines) === "painted", "the jump's lines were not painted");
  say("its lines are in the page, in a frame of their own", one, undefined, {
    lines: "painted",
    targetTop: one.sectionOf("src/h.py").getBoundingClientRect().top,
    lineRows: one.sectionOf("src/h.py").find("diff-split-row").length,
  });

  // Files above it fill in: its place does not move.
  clock += 100;
  await one.turn();
  say(
    "neighbours on screen follow, one at a time, once the jump has what it asked for",
    one,
    undefined,
    {
      targetTop: one.sectionOf("src/h.py").getBoundingClientRect().top,
    },
  );
  while (one.inFlight().length > 0) {
    const asked = one.inFlight()[0];
    assert(one.inFlight().length === 1, "two requests in flight");
    one.answer(asked.file, 40);
    await one.turn();
    clock += 20;
    await one.turn();
    assert(
      Math.abs(one.sectionOf("src/h.py").getBoundingClientRect().top) < 0.5,
      "the jump's file moved as a neighbour filled in",
    );
  }
  say("everything on screen has arrived, and the file has not moved", one, undefined, {
    targetTop: one.sectionOf("src/h.py").getBoundingClientRect().top,
  });

  // ── A file near the end: room past the last file ──────────────
  const last = mount();
  await last.turn();
  clock += 1000;
  const toLast = last.handle.scrollToFile("src/last.py");
  say("the last file reaches the top: room past the end, which is what it takes", last, toLast, {
    targetTop: last.sectionOf("src/last.py").getBoundingClientRect().top,
    roomPastTheEnd: last.pane.find("diff-end-spacer")[0].style.height,
  });
  last.answer("src/last.py", 2);
  await nextTask();
  await last.turn();
  say("with its lines there is less room to add, and it is still at the top", last, undefined, {
    targetTop: last.sectionOf("src/last.py").getBoundingClientRect().top,
    roomPastTheEnd: last.pane.find("diff-end-spacer")[0].style.height,
  });

  // ── A held key ────────────────────────────────────────────────
  const held = mount();
  await held.turn();
  clock += 1000;
  const walk = [
    "src/a.py",
    "src/moved.py",
    "src/gone.py",
    "src/f.py",
    "src/g.py",
    "src/h.py",
    "src/i.py",
  ];
  const jumps = [];
  for (const file of walk) {
    jumps.push(held.handle.scrollToFile(file));
    assert(
      Math.abs(held.sectionOf(file).getBoundingClientRect().top) < 0.5,
      `the bar of ${file} was not at the top at once`,
    );
    assert(held.inFlight().length <= 1, "a held key had two requests in flight");
    clock += 33;
    await held.turn();
  }
  say("a key held through seven files: at most the first request and none since", held, undefined, {
    outcomes: await Promise.all(jumps.slice(0, -1).map((step) => step.lines)),
  });
  clock += view.JUMP_QUIET_MS;
  await held.turn();
  say("the key comes up: after the quiet moment, the file it rests on", held);
  held.answer("src/i.py", 3);
  await nextTask();
  await held.turn();
  assert((await jumps.at(-1).lines) === "painted", "the resting file's lines were not painted");

  // A file that fails, and a jump to a file with nothing to ask for.
  const failing = mount();
  await failing.turn();
  clock += 1000;
  const refused = failing.handle.scrollToFile("src/f.py");
  // A failed file is reported to the console too, which a transcript of this session is not.
  const realError = console.error;
  console.error = () => {};
  failing.refuse("src/f.py");
  await nextTask();
  await failing.turn();
  console.error = realError;
  say(
    "a file the server refuses: an answer, and it says so where the lines would be",
    failing,
    undefined,
    {
      lines: await refused.lines,
      body: failing.sectionOf("src/f.py").find("diff-availability")[0].textContent,
    },
  );
  clock += 1000;
  const binary = failing.handle.scrollToFile("gone.bin");
  say("a binary file has no lines to ask for", failing, binary, { lines: await binary.lines });
  const ready = failing.handle.scrollToFile("first.py");
  say("a file already here", failing, ready, { lines: await ready.lines });

  // ── The key that caused a jump does not release its pin ───────
  // A list jumps on a key; its handler may run before or after the view's own, which
  // releases the pin on any key. The event is older than the pin either way.
  const keyed = mount();
  await keyed.turn();
  clock += 1000;
  const pressedAt = performance.now();
  keyed.handle.scrollToFile("src/h.py");
  keyed.window.dispatch("keydown", { key: "ArrowDown", timeStamp: pressedAt });
  keyed.answer("src/h.py", 3);
  await nextTask();
  await keyed.turn();
  assert(
    Math.abs(keyed.sectionOf("src/h.py").getBoundingClientRect().top) < 0.5,
    "the key that caused a jump released its pin",
  );
  keyed.window.dispatch("keydown", { key: "ArrowDown", timeStamp: performance.now() });
  keyed.pane.scrollTop += 50;
  clock += 1000;
  await keyed.turn();
  const nextAsked = keyed.inFlight()[0];
  assert(nextAsked, "no file was asked for after the reader moved");
  keyed.answer(nextAsked.file, 40);
  await nextTask();
  await keyed.turn();
  assert(
    Math.abs(keyed.sectionOf("src/h.py").getBoundingClientRect().top + 50) < 0.5,
    "a key pressed after the jump did not hand the place back to the reader",
  );
  keyed.window.dispatch("keydown", { key: "ArrowDown" });
  assert(keyed.handle.scrollToFile("src/f.py").kind === "jumped", "a key with no clock jumps");

  // ── The scheduler: a request's answer is the request's, not the file's ──
  {
    const { scheduler, loads, log } = schedulerUnderScript();
    scheduler.add("f1", 1);
    scheduler.add("f2", 2);
    scheduler.add("f3", 3);
    scheduler.setNearby([
      ["f3", true],
      ["f2", true],
    ]);
    assert(loads.map((load) => load.id).join() === "f2", "observer order beat file order");
    scheduler.setNearby([
      ["f2", false],
      ["f1", true],
      ["f3", false],
    ]);
    assert(loads.map((load) => load.id).join() === "f2,f1", "a departed file started");
    assert(loads[0].signal.aborted, "a departed request stayed active");
    say(
      "a scroll batch drops departed files before choosing the first current candidate",
      undefined,
      undefined,
      {
        scheduler: log,
      },
    );
    scheduler.dispose();
  }
  {
    const { scheduler, loads } = schedulerUnderScript();
    scheduler.add("f1", 1);
    scheduler.add("f2", 2);
    scheduler.setNearby([["f2", true]]);
    scheduler.setNearby([["f1", true]]);
    assert(loads[0].signal.aborted, "earlier file did not preempt forward lookahead");
    assert(loads.map((load) => load.id).join() === "f2,f1");
    scheduler.dispose();
  }
  {
    const scripted = schedulerUnderScript();
    const { scheduler, loads, log, run } = scripted;
    scheduler.add("f7", 7);
    scheduler.setNearby([["f7", true]]); // load #1
    scheduler.setNearby([["f7", false]]); // abandoned: #1 aborted, f7 pending again
    scheduler.setNearby([["f7", true]]); // load #2
    assert(loads.length === 2 && loads[0].signal.aborted, "the first request was not cancelled");
    loads[0].reject(new DOMException("The user aborted a request.", "AbortError"));
    await nextTask();
    assert(
      !log.some((line) => line.startsWith("fail")),
      "an abandoned request's rejection failed its file",
    );
    loads[1].resolve({ lines: "f7" });
    await nextTask();
    run();
    assert(log.includes("render f7"), "the fresh request's answer was dropped");
    say("an abandoned request's late rejection is not its file's answer", undefined, undefined, {
      scheduler: log,
    });
  }
  {
    // An answer already in hand is rendered when its file leaves the viewport: the frame it
    // costs is less than asking again.
    const { scheduler, loads, log, run } = schedulerUnderScript();
    scheduler.add("f1", 1);
    scheduler.setNearby([["f1", true]]);
    loads[0].resolve({ lines: "f1" });
    await nextTask();
    scheduler.setNearby([["f1", false]]);
    run();
    assert(log.includes("render f1") && loads.length === 1, "an arrived answer was thrown away");
  }
  {
    // One file's render throwing is that file's failure, and the next file is still asked for.
    const { scheduler, loads, log, run } = schedulerUnderScript({ throwOn: "f1" });
    scheduler.add("f1", 1);
    scheduler.add("f2", 2);
    scheduler.setNearby([["f1", true]]);
    scheduler.setNearby([["f2", true]]);
    const lines = scheduler.jump("f1");
    loads[0].resolve({ lines: "f1" });
    await nextTask();
    clock += 1000; // past the jump's quiet moment, so the next file is asked for at once
    run();
    assert((await lines) === "failed", "a throwing render did not settle the jump");
    assert(log.includes("fail f1"), "a throwing render was not reported as the file's failure");
    run(); // let layout settle before continuing passive work
    assert(loads.length === 2 && loads[1].id === "f2", "a throwing render stopped the scheduler");
  }

  // ── A render that throws after its file is settled ─────────────
  // The production render settles the file before it builds its rows, so a throw there
  // reaches the scheduler's failure path with a file the view no longer holds (review of
  // #284, D4): the file says it failed where its lines would be, is counted apart from the
  // loaded ones, and the frame it ran in ends clean, so the next file is still asked for.
  {
    const broken = mount();
    await broken.turn();
    clock += 1000;
    const jump = broken.handle.scrollToFile("src/h.py");
    const realError = console.error;
    console.error = () => {};
    // A malformed answer: a hunk the render cannot read.
    broken.answerWith("src/h.py", { truncated: false, hunks: [null] });
    await nextTask();
    await broken.turn();
    console.error = realError;
    say(
      "a render that throws after its file is settled: said, counted, the frame clean",
      broken,
      undefined,
      {
        lines: await jump.lines,
        body: broken.sectionOf("src/h.py").find("diff-availability")[0]?.textContent ?? null,
      },
    );
    clock += 1000;
    await broken.turn();
    assert(broken.inFlight().length === 1, "the next file on screen was not asked for");

    // The worst case: the body refuses even the failure message, so the throw reaches the
    // scheduler, whose failure path finds no file to settle and settles nothing twice.
    const refusing = mount();
    await refusing.turn();
    clock += 1000;
    const stuck = refusing.handle.scrollToFile("src/h.py");
    refusing.sectionOf("src/h.py").find("diff-file-body")[0].append = () => {
      throw new Error("the body refuses");
    };
    console.error = () => {};
    refusing.answer("src/h.py", 3);
    await nextTask();
    await refusing.turn();
    console.error = realError;
    assert((await stuck.lines) === "failed", "a refused render did not settle the jump");
    assert(
      refusing.pane.find("diff-hydration-failure")[0].textContent ===
        "Could not load changes for 1 file.",
      "a refused render was not counted",
    );
    clock += 1000;
    await refusing.turn();
    assert(refusing.inFlight().length === 1, "a refused render stopped the scheduler");
  }

  // A collapsed file opens when it is gone to.
  const collapsed = mount();
  const bar = collapsed.sectionOf("first.py").find("diff-file-bar")[0];
  bar.dispatch("click");
  assert(collapsed.sectionOf("first.py").classList.contains("diff-file-collapsed"), "no collapse");
  collapsed.handle.scrollToFile("first.py");
  assert(
    !collapsed.sectionOf("first.py").classList.contains("diff-file-collapsed"),
    "going to a collapsed file left it collapsed",
  );

  // ── From the reader's own move, the place is theirs ───────────
  const moved = mount();
  await moved.turn();
  clock += 1000;
  moved.handle.scrollToFile("src/h.py");
  moved.pane.dispatch("wheel");
  moved.pane.scrollTop += 50;
  moved.answer("src/h.py", 40);
  await nextTask();
  await moved.turn();
  assert(
    Math.abs(moved.sectionOf("src/h.py").getBoundingClientRect().top + 50) < 0.5,
    "a wheel did not hand the place back to the reader",
  );

  // ── Ordinary scrolling keeps what is at the top ───────────────
  const reading = mount();
  await reading.turn();
  reading.pane.scrollTop =
    reading.sectionOf("src/g.py").getBoundingClientRect().top + reading.pane.scrollTop;
  clock += 1000;
  await reading.turn();
  const atTop = reading.topFile();
  say("the reader scrolls: the topmost file on screen is asked for, not all of them", reading);
  while (reading.inFlight().length > 0) {
    const asked = reading.inFlight()[0];
    reading.answer(asked.file, 40);
    await nextTask();
    await reading.turn();
    await reading.turn();
    assert(reading.topFile() === atTop, "a file filling in moved the file at the top");
  }
  say("as they fill in, the file at the top stays", reading, undefined, {
    top: reading.sectionOf(atTop).getBoundingClientRect().top,
  });
  reading.pane.scrollTop += 2000;
  await reading.turn();
  const passed = reading.inFlight()[0]?.file;
  reading.pane.scrollTop += 2000;
  await reading.turn();
  if (passed !== undefined) {
    say("a file the reader scrolled past is no longer asked for", reading);
  }

  const largeFirst = comparison();
  largeFirst.manifest.files[0].availability = "too_large";
  delete largeFirst.patches.f1;
  const pastLarge = mount(largeFirst);
  await pastLarge.turn();
  assert(
    pastLarge.inFlight()[0]?.file === "src/a.py",
    "a large first file stranded the next visible file",
  );
  pastLarge.answer("src/a.py");
  await pastLarge.turn();
  assert(
    pastLarge.sectionOf("src/a.py").find("diff-split-row").length === 3,
    "the next visible file stayed blank",
  );
  say("a first file that is too large does not strand the next visible file", pastLarge);

  // ── Ready files past the first screen are held, with their answers ──
  // A comparison's first page can be fifty files of rows, and drawing them all at mount was
  // one task the reader waited on (review of #284, E1). The mount draws the files whose
  // estimated top is within the pane and one more screen; every later ready file is a bar
  // that reserves its own rows and batch-hydrates in one rAF under HYDRATION_FRAME_BUDGET_MS
  // when reached, from the answer in hand, so nothing is asked for and nothing it draws differs.
  const heldPage = mount(readyComparison(16, 8, 2));
  say(
    "a first page of ready files: rows for the first screen and one more, the rest held",
    heldPage,
    undefined,
    {
      drawn: drawnFiles(heldPage),
      reserving: heldPage.pane
        .find("diff-file-body")
        .filter((body) => body.style["--diff-reserved-height"] || body.style.minHeight)
        .map((body) => pathOf(body.parentNode)),
      heldReserves: heldPage.sectionOf("r5.py").find("diff-file-body")[0].style[
        "--diff-reserved-height"
      ],
    },
  );
  assert(heldPage.requests.length === 0, "a held file was asked for");
  steps.push({
    step: "fileForPath: a held file is a ready file of the comparison",
    answers: [heldPage.handle.fileForPath("r9.py")],
  });
  await heldPage.turn();
  assert(
    drawnFiles(heldPage).join(",") === "r1.py,r2.py,r3.py,r4.py,r5.py,r6.py,r7.py,r8.py",
    "lookahead batch did not hydrate the held files within the downward lookahead in one frame",
  );

  // The reader scrolls: nearby held files batch-hydrate in one rAF within the time budget,
  // topmost first, and the file at the top stays where it is.
  heldPage.pane.scrollTop =
    heldPage.sectionOf("r10.py").getBoundingClientRect().top + heldPage.pane.scrollTop;
  const heldTop = heldPage.topFile();
  const beforeBatch = drawnFiles(heldPage);
  await heldPage.turn();
  const drawnInOneFrame = drawnFiles(heldPage).filter((file) => !beforeBatch.includes(file));
  assert(drawnInOneFrame.length > 1, "held files did not batch-hydrate in a single frame");
  assert(heldPage.topFile() === heldTop, "a held file filling in moved the file at the top");
  assert(
    Math.abs(heldPage.sectionOf(heldTop).getBoundingClientRect().top) < 0.5,
    "the file at the top drifted as held files filled in",
  );
  say(
    "the reader scrolls to them: held files batch-hydrate in one frame, topmost first, nothing asked for",
    heldPage,
    undefined,
    {
      drawnInOneFrame,
      top: heldPage.sectionOf(heldTop).getBoundingClientRect().top,
      rows: heldPage.sectionOf("r10.py").find("diff-split-row").length,
    },
  );
  assert(heldPage.requests.length === 0, "a held file on screen was asked for");

  // Time-budget batching in createHydrationScheduler: hydrates multiple held files in one
  // rAF with a single beginBatch/endBatch pair, stops once frameBudgetMs elapses, and always
  // hydrates at least one file per frame even if that file exceeds the budget.
  {
    let batchClock = 1000;
    const pendingFrames = [];
    const batchLog = [];
    let begins = 0;
    let ends = 0;
    const heldMap = new Map([
      ["h1", { id: "h1", cost: 3 }],
      ["h2", { id: "h2", cost: 3 }],
      ["h3", { id: "h3", cost: 3 }],
      ["h4", { id: "h4", cost: 15 }],
      ["h5", { id: "h5", cost: 2 }],
    ]);
    const batchScheduler = view.createHydrationScheduler({
      takeHeld: (id) => heldMap.get(id) ?? null,
      beginBatch() {
        begins += 1;
        return `anchor-${begins}`;
      },
      endBatch(anchor) {
        ends += 1;
        batchLog.push(`end:${anchor}`);
      },
      frameBudgetMs: view.HYDRATION_FRAME_BUDGET_MS,
      load() {
        throw new Error("held batch must not call async load");
      },
      render(id, payload) {
        batchClock += payload.cost;
        batchLog.push(`render:${id}`);
        return "painted";
      },
      fail(_id, error) {
        throw error;
      },
      abandon() {},
      frame: (callback) => pendingFrames.push(callback) && callback,
      cancelFrame(handle) {
        const at = pendingFrames.indexOf(handle);
        if (at >= 0) {
          pendingFrames.splice(at, 1);
        }
      },
      after: () => null,
      cancelAfter: () => {},
      now: () => batchClock,
    });
    for (const [index, id] of [...heldMap.keys()].entries()) {
      batchScheduler.add(id, index + 1);
    }
    batchScheduler.setNearby([...heldMap.keys()].map((id) => [id, true]));
    assert(pendingFrames.length === 1, "held batch scheduled more than one rAF");
    const runBatchFrames = () => {
      for (const cb of pendingFrames.splice(0)) {
        cb();
      }
    };
    // Frame 1: h1 (3ms), h2 (6ms), h3 (9ms >= 8ms budget -> yields after 3 files)
    runBatchFrames();
    assert(
      batchLog.join(",") === "render:h1,render:h2,render:h3,end:anchor-1" &&
        begins === 1 &&
        ends === 1,
      `unexpected frame 1 batch: ${batchLog.join(",")}`,
    );
    // Frame 2: h4 takes 15ms (> 8ms), still guarantees at least 1 file per frame
    assert(pendingFrames.length === 1, "remaining held files did not schedule next rAF");
    runBatchFrames();
    assert(
      batchLog.join(",") === "render:h1,render:h2,render:h3,end:anchor-1,render:h4,end:anchor-2" &&
        begins === 2 &&
        ends === 2,
      `unexpected frame 2 batch: ${batchLog.join(",")}`,
    );
    // Frame 3: h5 completes
    runBatchFrames();
    assert(
      batchLog.join(",") ===
        "render:h1,render:h2,render:h3,end:anchor-1,render:h4,end:anchor-2,render:h5,end:anchor-3" &&
        pendingFrames.length === 0,
      `unexpected frame 3 batch: ${batchLog.join(",")}`,
    );
    batchScheduler.dispose();
  }

  // A jump to a held file: at the top at once, the frame that shows its bar there draws no rows,
  // and its lines are in the frame after, with no request.
  const jumpHeldPage = mount(readyComparison(16, 8, 2));
  clock += 1000;
  const toHeld = jumpHeldPage.handle.scrollToFile("r14.py");
  const heldBar = jumpHeldPage.sectionOf("r14.py").getBoundingClientRect().top;
  await jumpHeldPage.turn();
  const rowsWithTheBar = jumpHeldPage.sectionOf("r14.py").find("diff-split-row").length;
  assert(rowsWithTheBar === 0, "a held file was drawn in the frame that shows its bar at the top");
  await jumpHeldPage.turn();
  say(
    "a jump to a held file: at the top at once, its bar's frame first, then its lines",
    jumpHeldPage,
    toHeld,
    {
      targetTop: heldBar,
      rowsInTheBarsFrame: rowsWithTheBar,
      lines: await toHeld.lines,
      lineRows: jumpHeldPage.sectionOf("r14.py").find("diff-split-row").length,
    },
  );
  assert(jumpHeldPage.requests.length === 0, "a jump to a held file asked for it");

  // A reservation must collapse with its body and return on reopen, whether its
  // answer is held or is still to be fetched.
  const disclosures = mount(readyComparison(12, 8, 2));
  const disclosureHeights = [];
  for (const file of ["r5.py", "d1.py"]) {
    const section = disclosures.sectionOf(file);
    const body = section.find("diff-file-body")[0];
    const bar = section.find("diff-file-bar")[0];
    const before = body.layoutHeight();
    bar.dispatch("click");
    const collapsed = body.layoutHeight();
    assert(collapsed === 0, "a collapsed reserved body left blank space");
    bar.dispatch("click");
    assert(body.layoutHeight() === before, "reopening lost the reserved height");
    disclosureHeights.push({ file, expanded: before, collapsed, reopened: body.layoutHeight() });
  }
  say("held and deferred reservations collapse and return on reopen", disclosures, undefined, {
    heights: disclosureHeights,
  });

  // Both layouts must reserve the rows they will actually draw, for answers in
  // hand and the manifest estimate alike.
  const switchingDocument = readyComparison(12, 8, 2);
  switchingDocument.patches.r10.hunks[0].lines.unshift(
    ...Array.from({ length: 4 }, (_, index) => ({ op: "del", text: `old ${index}` })),
  );
  const switching = mount(switchingDocument);
  const reservedHeight = (file) =>
    switching.sectionOf(file).find("diff-file-body")[0].layoutHeight();
  const splitHeights = [reservedHeight("r10.py"), reservedHeight("d1.py")];
  switching.changeLayout("unified");
  const unifiedHeights = [reservedHeight("r10.py"), reservedHeight("d1.py")];
  assert(
    unifiedHeights[0] === splitHeights[0] + 4 * ROW_PX,
    "held reservation kept its old layout",
  );
  assert(
    unifiedHeights[1] === splitHeights[1] + ROW_PX,
    "deferred reservation kept its old layout",
  );
  switching.changeLayout("split");
  assert(reservedHeight("r10.py") === splitHeights[0], "switching back lost the held reservation");
  say(
    "a layout choice updates held and deferred reservations before their rows are drawn",
    switching,
    undefined,
    {
      split: splitHeights,
      unified: unifiedHeights,
    },
  );

  const resizing = mount(switchingDocument, { observeWidth: true });
  const heightAtWidth = () =>
    ["r10.py", "d1.py"].map((file) =>
      resizing.sectionOf(file).find("diff-file-body")[0].layoutHeight(),
    );
  resizing.resize(600);
  await resizing.turn();
  assert(
    JSON.stringify(heightAtWidth()) === JSON.stringify(unifiedHeights),
    "narrowing kept the old reservations",
  );
  resizing.resize(800);
  await resizing.turn();
  assert(
    JSON.stringify(heightAtWidth()) === JSON.stringify(splitHeights),
    "widening kept the old reservations",
  );
  say(
    "a width-triggered layout change updates held and deferred reservations too",
    resizing,
    undefined,
    {
      split: heightAtWidth(),
    },
  );

  const following = mount(readyComparison(12, 8, 2));
  const currentFiles = [];
  const unfollow = following.handle.onCurrentFile((file) => currentFiles.push(file?.path ?? null));
  following.pane.scrollTop = 20;
  for (let event = 0; event < 5; event += 1) {
    following.pane.dispatch("scroll");
  }
  await following.turn();
  assert(currentFiles.length === 1, "scrolling inside a file repeated its notification");
  following.handle.scrollToFile("r9.py");
  await following.turn();
  assert(following.handle.currentFile()?.path === "r9.py", "a held bar was not the current file");
  following.handle.scrollToFile("d1.py");
  await following.turn();
  const deferredCurrent = following.handle.currentFile();
  assert(
    deferredCurrent?.path === "d1.py" && deferredCurrent.availability === "deferred",
    "a deferred bar was not the current file",
  );
  unfollow();
  unfollow();
  following.handle.scrollToFile("r2.py");
  await following.turn();
  assert(currentFiles.join(",") === "r1.py,r9.py,d1.py", "unsubscribe kept notifying");
  let disposalReports = 0;
  following.handle.onCurrentFile(() => {
    disposalReports += 1;
  });
  following.pane.dispatch("scroll");
  following.handle.dispose();
  await following.turn();
  assert(
    disposalReports === 1 && following.handle.currentFile() === null,
    "disposal kept current-file work alive",
  );
  steps.push({
    step: "the current-file subscription follows held and deferred bars, suppresses repeats, and stops",
    files: currentFiles,
  });

  const many = mount(readyComparison(2048, 1, 0));
  many.pane.scrollTop = many.sectionOf("r1700.py").getBoundingClientRect().top;
  geometryReads = 0;
  assert(
    many.handle.currentFile()?.path === "r1700.py",
    "the current-file bisection picked another file",
  );
  assert(geometryReads <= 20, "the current-file lookup measured every section");
  steps.push({ step: "the current-file lookup bisects 2,048 sections", geometryReads });

  // A held key over held files draws nothing until it comes up, then the file it rests on.
  const keyPage = mount(readyComparison(16, 8, 0));
  await keyPage.turn();
  clock += 1000;
  const heldWalk = ["r10.py", "r11.py", "r12.py", "r13.py", "r14.py"];
  const heldJumps = [];
  for (const file of heldWalk) {
    const drawnBefore = drawnFiles(keyPage).length;
    heldJumps.push(keyPage.handle.scrollToFile(file));
    clock += 33;
    await keyPage.turn();
    assert(
      Math.abs(keyPage.sectionOf(file).getBoundingClientRect().top) < 0.5,
      `the bar of ${file} was not at the top at once`,
    );
    if (file !== heldWalk[0]) {
      assert(drawnFiles(keyPage).length === drawnBefore, "a held key drew a file it passed");
    }
  }
  clock += view.JUMP_QUIET_MS;
  await keyPage.turn();
  await keyPage.turn();
  say(
    "a key held over held files: nothing drawn it passed, then the file it rests on",
    keyPage,
    undefined,
    {
      outcomes: await Promise.all(heldJumps.map((step) => step.lines)),
      drawn: drawnFiles(keyPage),
    },
  );
  assert(keyPage.requests.length === 0, "a held key over held files asked for one");

  // Held and deferred files do not add a routine loading notice.
  const mixed = mount(readyComparison(6, 8, 3));
  assert(mixed.pane.find("diff-hydration-failure")[0].hidden === true);
  say("mixed ready and deferred files have no routine loading notice", mixed, undefined, {
    drawn: drawnFiles(mixed),
  });

  // A diff that fits is drawn at mount, whole, as it always was: nothing held, nothing observed.
  const observersBefore = ScriptedObserver.all.length;
  const small = mount(readyComparison(3, 4, 0));
  say("a diff that fits is drawn whole at mount, as before", small, undefined, {
    drawn: drawnFiles(small),
    reserving: small.pane
      .find("diff-file-body")
      .filter((body) => body.style["--diff-reserved-height"] || body.style.minHeight).length,
    observers: ScriptedObserver.all.length - observersBefore,
  });

  // Where nothing is laid out there is no screen to measure, and every ready file is drawn.
  const unmeasured = mount(readyComparison(12, 8, 0), { laidOut: false });
  say(
    "nothing laid out to measure: every ready file is drawn at mount, as before",
    unmeasured,
    undefined,
    {
      drawn: drawnFiles(unmeasured).length,
    },
  );

  // Replaced and disposed: a held file is never drawn into a view that is gone.
  const replaced = mount(readyComparison(12, 8, 0));
  replaced.pane.scrollTop =
    replaced.sectionOf("r8.py").getBoundingClientRect().top + replaced.pane.scrollTop;
  replaced.observer.report(replaced.pane);
  await nextTask();
  const pendingFrames = frames.length;
  const replacedRoot = replaced.pane.children[0];
  const replacement = mount(readyComparison(3, 4, 0));
  for (const frame of frames.splice(0)) {
    frame(clock);
  }
  await nextTask();
  assert(pendingFrames === 1, "a held file on screen was not waiting for its frame");
  assert(
    replacedRoot.find("diff-file").filter((section) => section.find("diff-split-row").length > 0)
      .length === 4,
    "a replaced view drew a held file after it was disposed",
  );
  assert(replaced.observer.observed.size === 0, "a replaced view kept observing its held files");
  assert(replaced.pane.children.length === 0, "a replaced view left its root");
  assert(drawnFiles(replacement).length === 3, "the replacement was not drawn whole");
  replacement.handle.dispose();

  // ── Bounds, in the fixture's own arithmetic ───────────────────
  const reservations = [
    [{ additions: 10, deletions: 0 }, "unified"],
    [{ additions: 10, deletions: 5 }, "unified"],
    [{ additions: 10, deletions: 5 }, "split"],
    [{ additions: 5000, deletions: 0 }, "unified"],
  ].map(
    ([counts, layout]) =>
      `+${counts.additions} -${counts.deletions} in ${layout}: ${view.reservedRows(counts, layout)} rows`,
  );
  const placements = [
    { paneTop: 0, paneHeight: 400, scrollTop: 100, targetTop: 300, contentBottom: 2000 },
    { paneTop: 0, paneHeight: 400, scrollTop: 100, targetTop: 300, contentBottom: 500 },
    { paneTop: 40, paneHeight: 400, scrollTop: 0, targetTop: 40, contentBottom: 70 },
  ].map((geometry) => view.jumpPlacement(geometry));
  const line = (op) => ({ op, text: op });
  const hunk = (...ops) => ({
    old_start: 1,
    old_count: 1,
    new_start: 1,
    new_count: 1,
    lines: ops.map(line),
  });
  const run = (op, count) => Array.from({ length: count }, () => op);
  const heldRows = [
    ["8 added lines", { hunks: [hunk(...run("add", 8))] }, "split"],
    [
      "context, 3 removed and 5 added, context",
      { hunks: [hunk("context", ...run("del", 3), ...run("add", 5), "context")] },
      "unified",
    ],
    [
      "context, 3 removed and 5 added, context",
      { hunks: [hunk("context", ...run("del", 3), ...run("add", 5), "context")] },
      "split",
    ],
    ["a run of 50 added lines, which folds", { hunks: [hunk(...run("add", 50))] }, "unified"],
    [
      "two hunks of one line each, truncated",
      { truncated: true, hunks: [hunk("add"), hunk("del")] },
      "unified",
    ],
  ].map(([what, patch, layout]) => `${what} in ${layout}: ${view.patchRows(patch, layout)} rows`);
  assert(
    JSON.stringify(
      view.patchRowCounts({ truncated: true, hunks: [hunk("add"), hunk("del")] }, "unified"),
    ) === JSON.stringify({ lines: 2, headers: 2, folds: 0, notices: 1 }),
    "held geometry lost headers or truncated notice",
  );
  assert(
    JSON.stringify(view.patchRowCounts({ hunks: [hunk(...run("add", 50))] }, "unified")) ===
      JSON.stringify({ lines: 20, headers: 1, folds: 1, notices: 0 }),
    "held geometry counted the fold control as a code line",
  );
  assert(
    JSON.stringify(
      view.patchRowCounts(
        { hunks: [hunk("context", ...run("del", 3), ...run("add", 5), "context")] },
        "split",
      ),
    ) === JSON.stringify({ lines: 7, headers: 1, folds: 0, notices: 0 }),
    "split geometry lost paired or context rows",
  );
  const firstScreens = [
    { paneHeight: 400, rootTop: 0, barPx: 30, rowPx: 20 },
    { paneHeight: 900, rootTop: 300, barPx: 30, rowPx: 20 },
    { paneHeight: 900, rootTop: 1200, barPx: 30, rowPx: 20 },
    null,
  ].map(
    (screen) =>
      `${screen === null ? "nothing measured" : `a ${screen.paneHeight} px pane, the diff ${screen.rootTop} px down`}: ${view.firstScreenBudget(screen)} px`,
  );

  // ── Disposal ──────────────────────────────────────────────────
  const leaving = mount();
  await leaving.turn();
  clock += 1000;
  const going = leaving.handle.scrollToFile("src/f.py");
  leaving.handle.dispose();
  assert((await going.lines) === "superseded", "a jump outlived its view");
  assert(leaving.requests[0].signal.aborted, "a dispose left a request running");
  const afterwards = leaving.handle.scrollToFile("src/f.py");
  assert(afterwards.kind === "disposed", "a disposed view jumped");
  assert(leaving.pane.children.length === 0, "a disposed view left its root");
  assert(leaving.pane.listeners.get("wheel")?.length === 0, "a dispose left a listener");

  globalThis.setTimeout = realSetTimeout;
  globalThis.clearTimeout = realClearTimeout;
  Date.now = realNow;
  fs.writeSync(
    1,
    `${JSON.stringify({ steps, reservations, placements, heldRows, firstScreens }, null, 2)}\n`,
  );
  finished = true;
}

// A step that awaits a promise nothing will settle empties the event loop, and Node then
// exits cleanly having printed nothing: that is a failure, not a pass.
let finished = false;
process.on("exit", (code) => {
  if (code === 0 && !finished) {
    console.error("the session stopped before its last step: a promise it awaited never settled");
    process.exitCode = 1;
  }
});

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
