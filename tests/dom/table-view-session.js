// Browserless session: the table view, driven through a scripted page.
//
// The table plugin (src/metabrowser/builtin_plugins/table/) draws one table of a tabular
// source from the table routes. The server sorts, filters, searches, pages, and counts
// (table_source.py and the delimited source); the page owns what the address says the
// view shows, which rows it draws, the focus, the open record, and the columns that fit
// (table-model.js), and draws what the routes answer (table-view.js).
//
// This loads both production modules whole and drives `mountTable` through a page of
// stand-ins: the SDK's `fetchPluginData`, `navigation`, and `tooltip`; a window whose
// timers and animation frames the session runs; a history Back walks; and a DOM of just
// enough nodes to read the view back (pulls-test-dom.js). The answers are the server's,
// recorded in tests/fixtures/table-view-responses.json,
// tests/fixtures/table-view-long-responses.json,
// tests/fixtures/table-view-bounds-responses.json, and
// tests/fixtures/table-view-records-responses.json by tests/test_table_view_session.py,
// which fails when they drift; a request the recordings do not hold fails the session. A
// generation, which names a file's identity and time, is recorded as `G`. The bounds
// recording's answers are the server's with a bound lowered for one small file, as that
// recorder says.
//
// Each step prints what the page shows after it, and the requests it made. Exits 1 on a
// failed invariant.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const plugin = path.join(repoRoot, "src/metabrowser/builtin_plugins/table");
const answers = {};
for (const name of [
  "table-view-responses.json",
  "table-view-long-responses.json",
  "table-view-bounds-responses.json",
  "table-view-records-responses.json",
]) {
  Object.assign(
    answers,
    JSON.parse(fs.readFileSync(path.join(repoRoot, "tests/fixtures", name), "utf8")).answers,
  );
}

// The live table's answers at each version of its file (tests/test_table_view_session.py
// `LIVE`), and the version on disk now; a step that changes the file moves it.
const liveVersions = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/table-view-live-responses.json"), "utf8"),
).versions;
let liveVersion = "G1";
// The windowed live table's answers at each version (`LIVE_WINDOW`), and the one on disk.
const windowVersions = JSON.parse(
  fs.readFileSync(
    path.join(repoRoot, "tests/fixtures/table-view-live-window-responses.json"),
    "utf8",
  ),
).versions;
let windowVersion = "W1";
/** How long each read of the live file takes; a step makes it slow. */
let liveReadMs = 0;

// ── A DOM of just enough nodes ─────────────────────────────────

/** The pulls DOM's element, with every listener of a type, a box, and form values. */
class Element extends FakeElement {
  constructor(tag) {
    super(tag);
    this.handlers = new Map();
    this.scrollTop = 0;
    this.clientHeight = 0;
    this.clientWidth = 0;
    this.value = "";
    this.checked = false;
    this.selected = false;
  }
  addEventListener(type, listener) {
    const list = this.handlers.get(type) ?? [];
    list.push(listener);
    this.handlers.set(type, list);
  }
  removeEventListener(type, listener) {
    const list = this.handlers.get(type) ?? [];
    this.handlers.set(
      type,
      list.filter((item) => item !== listener),
    );
  }
  getBoundingClientRect() {
    return { top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0 };
  }
  get options() {
    return this.childNodes.filter((node) => node.localName === "option");
  }
}

// The document's listeners by type, bubbling, and those it captures, which hear an event
// before its target does (a menu's outside press, docs/design-system.md, "Every Menu Closes
// Alike").
const documentListeners = new Map();
const documentCaptures = new Map();
/** @param {boolean | {capture?: boolean} | undefined} options */
const capturing = (options) => (typeof options === "boolean" ? options : Boolean(options?.capture));
const documentStandIn = {
  createElement: (tag) => new Element(tag),
  body: new Element("body"),
  activeElement: null,
  // A step hides and shows the page as a browser's visibilitychange does.
  visibilityState: "visible",
  addEventListener(type, listener, options) {
    const listeners = capturing(options) ? documentCaptures : documentListeners;
    listeners.set(type, [...(listeners.get(type) ?? []), listener]);
  },
  removeEventListener(type, listener, options) {
    const listeners = capturing(options) ? documentCaptures : documentListeners;
    listeners.set(
      type,
      (listeners.get(type) ?? []).filter((item) => item !== listener),
    );
  },
};
/** The page becomes *state*, "hidden" or "visible". */
function visibility(state) {
  documentStandIn.visibilityState = state;
  for (const listener of documentListeners.get("visibilitychange") ?? []) {
    listener({ type: "visibilitychange" });
  }
}
globalThis.document = documentStandIn;

/** Every element under *node*, in document order. */
function* walk(node) {
  for (const child of node.childNodes ?? []) {
    if (child instanceof Element) {
      yield child;
      yield* walk(child);
    }
  }
}

function find(node, test) {
  for (const element of walk(node)) {
    if (test(element)) {
      return element;
    }
  }
  return null;
}

function findAll(node, test) {
  return [...walk(node)].filter(test);
}

const hasClass = (name) => (element) => element.classes.has(name);

/**
 * Dispatch *type* at *target*: the document's capturing listeners, then the target's and
 * every ancestor's, then the document's own, unless one stops it.
 */
function dispatch(target, type, init = {}) {
  let prevented = false;
  let stopped = false;
  const event = {
    type,
    target,
    button: 0,
    shiftKey: false,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    ...init,
    get defaultPrevented() {
      return prevented;
    },
    preventDefault() {
      prevented = true;
    },
    stopPropagation() {
      stopped = true;
    },
  };
  for (const listener of [...(documentCaptures.get(type) ?? [])]) {
    listener(event);
  }
  for (let node = target; node && !stopped; node = node.parentNode) {
    for (const listener of node.handlers?.get(type) ?? []) {
      listener(event);
    }
  }
  for (const listener of stopped ? [] : [...(documentListeners.get(type) ?? [])]) {
    listener(event);
  }
  return { prevented, event };
}

function click(target, init) {
  return dispatch(target, "click", init);
}

function key(target, keyName, init = {}) {
  return dispatch(target, "keydown", { key: keyName, ...init });
}

// ── The page's services ────────────────────────────────────────

const timers = [];
let clock = 0;
const windowListeners = new Map();
const pageWindow = {
  addEventListener(type, listener) {
    windowListeners.set(type, [...(windowListeners.get(type) ?? []), listener]);
  },
  removeEventListener(type, listener) {
    windowListeners.set(
      type,
      (windowListeners.get(type) ?? []).filter((item) => item !== listener),
    );
  },
  setTimeout(callback, ms) {
    const timer = { at: clock + ms, callback };
    timers.push(timer);
    return timer;
  },
  clearTimeout(timer) {
    const index = timers.indexOf(timer);
    if (index >= 0) {
      timers.splice(index, 1);
    }
  },
  requestAnimationFrame(callback) {
    return pageWindow.setTimeout(callback, 16);
  },
  cancelAnimationFrame(timer) {
    pageWindow.clearTimeout(timer);
  },
  getSelection: () => ({ isCollapsed: true, toString: () => "" }),
  // The session's clock, which a live read's cost advances.
  performance: { now: () => clock },
};

function emit(type) {
  for (const listener of windowListeners.get(type) ?? []) {
    listener({ type });
  }
}

/** Let *ms* pass: run the timers and frames due, in order. */
function tick(ms) {
  clock += ms;
  for (;;) {
    timers.sort((a, b) => a.at - b.at);
    const due = timers[0];
    if (!due || due.at > clock) {
      return;
    }
    timers.shift();
    due.callback();
  }
}

/**
 * The address's history: the shell's navigation as a plugin sees it, and the browser's
 * address. `writes` counts the view's own history writes (its place). A push the browser
 * drops, as Chrome drops every history call past 200 in 10 seconds, is `dropPushes`: the
 * shell's target moves (`shellTarget`), and the browser's entries and address do not.
 */
const entries = [];
let position = -1;
let writes = 0;
let dropPushes = 0;
let shellTarget = null;
const history = {
  state: null,
  get length() {
    return entries.length;
  },
  back() {
    position -= 1;
    shellTarget = null;
    history.state = entries[position].state;
    emit("popstate");
  },
  replaceState(state) {
    writes += 1;
    history.state = state;
    entries[position].state = state;
  },
};
const location = {
  get search() {
    const query = entries[position]?.target.query ?? "";
    return query ? `?${query}` : "";
  },
};

const requests = [];
const unrecorded = [];
let hold = null;
const tooltips = [];

/** A request as the recordings key it: its parameters by name, a list's values in order. */
function keyOf(route, params) {
  const sorted = Object.entries(params).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const query = new URLSearchParams();
  for (const [name, value] of sorted) {
    for (const item of Array.isArray(value) ? value : [value]) {
      query.append(name, String(item));
    }
  }
  return `${route}?${query}`;
}

const shellSdk = require("./sdk-sandbox.js").createSdkSandbox().metabrowser;
const sdk = {
  menus: shellSdk.menus,
  anchoredScrollTop: shellSdk.anchoredScrollTop,
  fileTypeIcon: (path) => ({
    ...shellSdk.fileTypeIcon(path),
    style: `--fixture-file-color:${path}`,
  }),
  escapeHtml: (value) => String(value).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`),
  tooltip: {
    show: (html, anchor) => tooltips.push({ show: html, anchor: anchor.className }),
    hide: (within) => tooltips.push({ hide: within?.className ?? null }),
  },
  navigation: {
    current: () => shellTarget ?? (position >= 0 ? entries[position].target : null),
    href: (target) => `/view/${target.path}${target.query ? `?${target.query}` : ""}`,
    async open(target, how = {}) {
      const nextState = how.state !== undefined ? how.state : null;
      const entry = { target: { path: target.path, query: target.query ?? "" }, state: nextState };
      shellTarget = null;
      if (!how.replace && dropPushes > 0) {
        dropPushes -= 1;
        shellTarget = entry.target;
        return;
      }
      if (how.replace && position >= 0) {
        const preserved = how.state !== undefined ? how.state : entries[position].state;
        entries[position] = { ...entry, state: preserved };
        history.state = preserved;
      } else {
        entries.splice(position + 1);
        entries.push(entry);
        position += 1;
        history.state = nextState;
      }
    },
  },
  async fetchPluginData(pluginName, route, params, options) {
    assert.equal(pluginName, "table");
    const key = keyOf(route, params);
    requests.push(key);
    if (hold) {
      await new Promise((resolve) => hold.push(resolve));
    }
    if (options?.signal?.aborted) {
      const error = new Error("aborted");
      error.name = "AbortError";
      throw error;
    }
    if (params.path === "live.csv") {
      // What a read of the live file costs the server, in the session's clock.
      clock += liveReadMs;
    }
    const answer =
      params.path === "live.csv"
        ? liveVersions[liveVersion][key]
        : params.path === "live-window.csv"
          ? windowVersions[windowVersion].answers[key]
          : answers[key];
    if (!answer) {
      unrecorded.push(key);
      throw Object.assign(new Error(`unrecorded ${key}`), { status: 599 });
    }
    if (answer.status !== 200) {
      throw Object.assign(new Error(`fetchPluginData table/${route}: ${answer.status}`), {
        status: answer.status,
        payload: answer.body,
      });
    }
    return JSON.parse(JSON.stringify(answer.body));
  },
};

// ── Reading the page back ──────────────────────────────────────

function text(node) {
  return node ? node.textContent.replace(/\s+/g, " ").trim() : null;
}

function cellText(td) {
  const box = td.firstChild;
  const parts = [text(td)];
  if (box?.classes?.has("data-literal")) {
    parts.push("[mono]");
  }
  if (td.classes.has("data-num")) {
    parts.push("[num]");
  }
  for (const kind of ["null", "absent", "empty"]) {
    if (box?.classes?.has(`table-cell-${kind}`)) {
      parts.push(`[${kind}]`);
    }
  }
  return parts.join(" ");
}

/** What the page shows: the address, the toolbar, the header, and the drawn rows. */
function shown(view, { rows = 6 } = {}) {
  const root = view.container;
  const table = find(root, (node) => node.localName === "table");
  const body = find(table, (node) => node.localName === "tbody");
  const drawn = body.childNodes.filter((tr) => !tr.classes.has("table-spacer"));
  const spacers = body.childNodes
    .filter((tr) => tr.classes.has("table-spacer"))
    .map((tr) => tr.firstChild.attributes.get("style"));
  const heads = findAll(
    table,
    (node) => node.localName === "th" && node.attributes.get("scope") === "col",
  );
  const record = find(root, hasClass("table-record"));
  return {
    address: sdk.navigation.current()?.query ?? "",
    status: text(find(root, hasClass("table-status"))),
    chips: findAll(root, hasClass("table-chip")).map((chip) => text(chip.firstChild)),
    notes: findAll(root, hasClass("table-notice")).map(text),
    empty: text(find(root, hasClass("table-empty"))),
    table: table.hidden
      ? "hidden"
      : {
          role: table.attributes.get("role") ?? "table",
          rowcount: table.attributes.get("aria-rowcount") ?? null,
          lines: table.classes.has("table-lines-2") ? 2 : 1,
          header: heads.map((th) => {
            const sort = th.attributes.get("aria-sort");
            return `${text(th).replace("▾", "").trim()}${sort ? ` (${sort})` : ""}`;
          }),
          drawn: drawn.length,
          first: drawn[0]?.attributes.get("aria-rowindex") ?? drawn[0]?.dataset.index,
          spacers,
          rows: drawn
            .slice(0, rows)
            .map((tr) =>
              tr.childNodes
                .map((cell) => (cell.localName === "th" ? text(cell) : cellText(cell)))
                .join(" | "),
            ),
        },
    record: record.hidden ? null : recordShown(record),
    focus: describeFocus(view),
  };
}

/** The record: its heading, notes, and each field with its type and value. */
function recordShown(record) {
  const list = find(record, (node) => node.localName === "dl");
  const fields = [];
  for (const node of list?.childNodes ?? []) {
    if (node.localName === "dt") {
      fields.push(`${text(node.firstChild ?? node)} (${text(node.childNodes[1])}):`);
    } else if (node.localName === "dd") {
      fields[fields.length - 1] += ` ${node.childNodes.map(text).join(" / ")}`;
    }
  }
  return {
    back: text(find(record, hasClass("table-back"))),
    title: text(find(record, hasClass("table-record-title"))),
    notes: findAll(record, (node) => node.parentNode === record && node.localName === "p").map(
      text,
    ),
    fields,
  };
}

function describeFocus(view) {
  const active = documentStandIn.activeElement;
  if (!active || !view.container.contains(active)) {
    return null;
  }
  const tr = (() => {
    for (let node = active; node; node = node.parentNode) {
      if (node.localName === "tr") {
        return node;
      }
    }
    return null;
  })();
  const tabStops = findAll(
    view.container,
    (node) => node.attributes.get("tabindex") === "0",
  ).length;
  return {
    on: active.localName,
    row: tr?.dataset.index ?? null,
    text: text(active).slice(0, 40),
    tabStops,
  };
}

function takeRequests() {
  return requests.splice(0);
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

// ── The session ────────────────────────────────────────────────

const transcript = {};
function step(name, value) {
  transcript[name] = value;
}

let model;
let mountTable;
let LIVE_COALESCE;
let placeSaveMs;

function mount(file, query = "", context = {}) {
  entries.splice(0);
  position = -1;
  void sdk.navigation.open({ path: file, query });
  const container = new Element("div");
  documentStandIn.body.append(container);
  const handle = mountTable(
    container,
    { path: file, ...context },
    {
      sdk,
      window: pageWindow,
      history,
      location,
      document: documentStandIn,
    },
  );
  return { container, handle, scroller: find(container, hasClass("table-scroll")) };
}

function headerButton(view, name, className = "table-sort") {
  return find(view.container, (node) => node.classes.has(className) && node.dataset.field === name);
}

function rowsOf(view) {
  const body = find(view.container, (node) => node.localName === "tbody");
  return body.childNodes.filter((tr) => !tr.classes.has("table-spacer"));
}

async function wholeTable() {
  const view = mount("people.csv");
  await ready(view);
  step("a small table, read and drawn whole", { requests: takeRequests(), ...shown(view) });

  click(
    find(headerButton(view, "score"), (node) => node.localName === "span") ??
      headerButton(view, "score"),
  );
  await settle();
  step("its score header, pressed: ascending", { requests: takeRequests(), ...shown(view) });
  click(headerButton(view, "score"));
  await settle();
  step("pressed again: descending", { requests: takeRequests(), ...shown(view) });
  click(headerButton(view, "score"));
  await settle();
  const fileOrder = shown(view);
  step("and again: the file's order, which asks again", {
    requests: takeRequests(),
    address: fileOrder.address,
    header: fileOrder.table.header,
  });

  const trueValue = find(
    view.container,
    (node) => node.classes.has("table-value-filter") && node.textContent === "true",
  );
  click(trueValue);
  await settle();
  step("a boolean value, pressed: a filter", { requests: takeRequests(), ...shown(view) });
  click(find(view.container, hasClass("table-chip-remove")));
  await settle();
  step("its chip's ×: the filter gone", {
    requests: takeRequests(),
    address: shown(view).address,
    status: shown(view).status,
    chips: shown(view).chips,
  });

  const search = find(view.container, hasClass("table-search"));
  search.value = "COMMA";
  dispatch(search, "input");
  tick(100);
  await settle();
  const early = takeRequests();
  tick(200);
  await settle();
  step("typed in Search: asked once the typing pauses, the entry replaced", {
    "requests before the pause": early,
    requests: takeRequests(),
    entries: entries.length,
    ...shown(view),
  });
  search.value = "";
  dispatch(search, "keydown", { key: "Enter" });
  await settle();
  takeRequests();

  // The keyboard: one Tab stop, rows by j and k, cells by the arrows, Enter opens.
  const first = rowsOf(view)[0];
  first.focus();
  key(first, "j");
  key(documentStandIn.activeElement, "j");
  key(documentStandIn.activeElement, "k");
  const moved = describeFocus(view);
  key(documentStandIn.activeElement, "ArrowRight");
  const onCell = describeFocus(view);
  key(documentStandIn.activeElement, "ArrowLeft");
  key(documentStandIn.activeElement, "ArrowLeft");
  step("the keyboard: j, j, k, then Right to a cell and Left back to the row", {
    "after j, j, k": moved,
    "after Right": onCell,
    "after Left, Left": describeFocus(view),
  });
  const before = entries.length;
  key(documentStandIn.activeElement, "Enter");
  await settle();
  step("Enter on the row: its record, an entry Back returns from", {
    requests: takeRequests(),
    "entries added": entries.length - before,
    ...shown(view),
  });
  click(find(view.container, hasClass("table-back")));
  await settle();
  step("Back to the table: the grid, the keyboard on the row it opened", {
    requests: takeRequests(),
    ...shown(view, { rows: 0 }),
  });

  // The header is in the grid's one Tab stop: Up from the first row, across its controls
  // with Right, and Down to the first row's cell in the column left.
  key(documentStandIn.activeElement, "k");
  key(documentStandIn.activeElement, "k");
  const onHeader = describeFocus(view);
  key(documentStandIn.activeElement, "ArrowRight");
  const onMenu = describeFocus(view);
  key(documentStandIn.activeElement, "ArrowRight");
  const onNext = describeFocus(view);
  key(documentStandIn.activeElement, "ArrowDown");
  step("the header: k from the first row, Right across its controls, Down to the row", {
    "after k, k": onHeader,
    "after Right": onMenu,
    "after Right again": onNext,
    "after Down": describeFocus(view),
    "header controls out of the Tab order": findAll(
      view.container,
      (node) => node.localName === "button" && node.attributes.get("tabindex") === "-1",
    ).length,
  });
  key(documentStandIn.activeElement, "ArrowLeft");
  key(documentStandIn.activeElement, "ArrowLeft");

  // A header's menu is a dialog: the focus arriving outside it closes it, and Escape
  // returns the focus to its button.
  click(headerButton(view, "name", "table-head-menu"));
  const dialog = find(view.container, hasClass("table-menu"));
  const searchBox = find(view.container, hasClass("table-search"));
  searchBox.focus();
  dispatch(searchBox, "focusin");
  const closedOnLeave = find(view.container, hasClass("table-menu")) === null;
  click(headerButton(view, "name", "table-head-menu"));
  key(documentStandIn.activeElement, "Escape");
  step("a header's menu: closed when the focus leaves it, and by Escape, to its button", {
    role: dialog.attributes.get("role"),
    label: dialog.attributes.get("aria-label"),
    "closed when the focus left": closedOnLeave,
    "open after Escape": find(view.container, hasClass("table-menu")) !== null,
    focus: describeFocus(view),
  });

  // The header menu: a filter typed into its form, and a column hidden.
  click(headerButton(view, "age", "table-head-menu"));
  const menu = find(view.container, hasClass("table-menu"));
  const items = findAll(menu, hasClass("menu-item")).map(text);
  const menuRole = menu.attributes.get("role");
  const form = find(menu, hasClass("table-filter-form"));
  const ops = find(form, hasClass("table-filter-op"));
  ops.value = "contains";
  find(form, hasClass("table-filter-value")).value = "9";
  dispatch(form, "submit");
  await settle();
  step("the age header's menu, and a filter from its form", {
    role: menuRole,
    "menu items": items,
    operators: ops.options.map((option) => option.attributes.get("value")),
    requests: takeRequests(),
    ...shown(view),
  });
  click(find(view.container, hasClass("table-chip-remove")));
  await settle();
  takeRequests();
  click(headerButton(view, "joined", "table-head-menu"));
  click(
    find(
      find(view.container, hasClass("table-menu")),
      (node) => node.classes.has("menu-item") && node.textContent === "Hide column",
    ),
  );
  await settle();
  step("Hide column: the reader's columns, in the address", {
    requests: takeRequests(),
    ...shown(view, { rows: 2 }),
  });
  click(find(view.container, hasClass("table-columns-button")));
  const columns = find(view.container, hasClass("table-menu"));
  const boxes = findAll(columns, (node) => node.localName === "input");
  const listed = boxes.map((box) => `${box.dataset.field}${box.checked ? " ✓" : ""}`);
  click(find(columns, hasClass("table-columns-reset")));
  await settle();
  step("Columns: each field, checked when shown; Default columns", {
    listed,
    requests: takeRequests(),
    address: shown(view).address,
    header: shown(view).table.header,
  });

  // Back walks the entries the steps pushed, and the view follows the address.
  history.back();
  await settle();
  step("Back: the address before, shown", {
    requests: takeRequests(),
    address: shown(view).address,
    header: shown(view).table.header,
  });

  const listeners = windowListeners.get("popstate").length;
  view.handle.dispose();
  view.handle.dispose();
  step("disposed: the window's listeners released", {
    "popstate listeners before": listeners,
    after: windowListeners.get("popstate").length,
    beforeprint: windowListeners.get("beforeprint").length,
  });
  view.container.remove();
}

async function ready(view) {
  await view.handle.ready;
  await settle();
  return view;
}

async function retainedDestinations() {
  const path = "people.csv";
  const view = await ready(mount(path, "q=COMMA"));
  const search = find(view.container, hasClass("table-search"));
  const snapshot = () => {
    const page = shown(view);
    return {
      address: page.address,
      search: search.value,
      rows: page.table.drawn,
      record: page.record?.title ?? null,
    };
  };
  const filtered = snapshot();
  takeRequests();
  view.handle.suspend();
  await sdk.navigation.open({ path: "notes.md" });
  await sdk.navigation.open({ path });
  view.handle.resume();
  await settle();
  const bare = snapshot();
  assert.equal(bare.search, "");
  assert.equal(bare.rows, 5);
  // Popstate fired while away. Only resume can read the earlier entry.
  view.handle.suspend();
  history.back();
  history.back();
  view.handle.resume();
  await settle();
  assert.deepEqual(snapshot(), filtered);
  view.handle.suspend();
  await sdk.navigation.open({ path, query: "record=%402" });
  view.handle.resume();
  await settle();
  const record = snapshot();
  assert.ok(record.record);
  await sdk.navigation.open({ path });
  emit("metabrowser:navigation-fragment");
  await settle();
  assert.deepEqual(snapshot(), bare);
  step("a retained file follows the address through a tree visit, Back, and a record link", {
    bare,
    back: filtered,
    record,
    requests: takeRequests(),
  });
  view.handle.dispose();
  assert.equal(windowListeners.get("metabrowser:navigation-fragment").length, 0);
  view.container.remove();
}

async function refusals() {
  const bad = mount("people.csv", "f.score=gt:high");
  await ready(bad);
  step("an address whose filter the route refuses", { requests: takeRequests(), ...shown(bad) });
  bad.handle.dispose();
  bad.container.remove();

  let watchState;
  sdk.watchFile = (_file, options) => {
    watchState = options.onState;
    return () => {};
  };
  const none = mount("people.csv", "f.name=eq:Zed");
  await ready(none);
  step("a filter no row matches", { requests: takeRequests(), ...shown(none) });
  watchState("live", null);
  const empty = find(none.container, hasClass("table-empty"));
  assert.ok(empty, "watch confirmation preserves the empty state");
  assert.match(text(empty), /^No rows match\./);
  const clear = find(empty, hasClass("table-clear"));
  assert.ok(clear);
  hold = [];
  click(clear);
  await settle();
  assert.equal(hold.length, 1, "the unfiltered query is pending");
  assert.deepEqual(takeRequests(), ["rows?limit=200&path=people.csv"]);
  watchState("live", null);
  assert.equal(shown(none).empty, null, "the old empty answer does not describe the new query");
  const [release] = hold;
  hold = null;
  release();
  await settle();
  assert.equal(rowsOf(none).length, 5);
  none.handle.dispose();
  none.container.remove();
  delete sdk.watchFile;

  const opened = mount("people.csv", "record=%404");
  await ready(opened);
  step("an address that names a record: the record, then the rows behind it", {
    requests: takeRequests(),
    ...shown(opened),
  });
  key(documentStandIn.activeElement, "Escape");
  await settle();
  const closed = shown(opened, { rows: 0 });
  step("Escape in the record: the table, the address without the record, replaced", {
    requests: takeRequests(),
    address: closed.address,
    entries: entries.length,
    record: closed.record,
    drawn: closed.table.drawn,
  });
  opened.handle.dispose();
  opened.container.remove();

  // A view replaced while its answers are on their way draws nothing from them.
  hold = [];
  const late = mount("people.csv");
  await settle();
  const waiting = hold.splice(0);
  late.handle.dispose();
  hold = null;
  for (const release of waiting) {
    release();
  }
  await settle();
  step("disposed before its answers arrived: nothing drawn", {
    requests: takeRequests(),
    rows: rowsOf(late).length,
    status: shown(late).status,
  });
  late.container.remove();
}

async function windowedTable() {
  const view = mount("long.csv");
  view.scroller.clientHeight = 363;
  view.scroller.clientWidth = 0;
  await ready(view);
  step("a table past the whole-table bound: a grid that draws a window", {
    requests: takeRequests(),
    ...shown(view, { rows: 2 }),
  });
  view.scroller.scrollTop = 150 * 32;
  dispatch(view.scroller, "scroll");
  tick(16);
  await settle();
  tick(16);
  step("scrolled to row 150: the window there, and the next page read ahead", {
    requests: takeRequests(),
    ...shown(view, { rows: 1 }),
  });

  const row = rowsOf(view)[0];
  row.focus();
  key(row, "End");
  await settle();
  const atEnd = shown(view, { rows: 1 });
  step("End: the last row held, scrolled into the window, focused", {
    scrollTop: view.scroller.scrollTop,
    first: atEnd.table.first,
    drawn: atEnd.table.drawn,
    focus: atEnd.focus,
  });
  key(documentStandIn.activeElement, "Home");
  key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
  key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
  const selected = findAll(
    view.container,
    (node) => node.attributes.get("aria-selected") === "true",
  ).length;
  let copied = null;
  const copy = dispatch(view.container.firstChild, "copy", {
    clipboardData: {
      setData: (type, value) => {
        copied = { type, value };
      },
    },
  });
  step("Home, then Shift-Down twice: three rows selected, which copy as tab-separated values", {
    selected,
    "copy handled": copy.prevented,
    copied,
  });
  const before = describeFocus(view);
  const chords = ["j", "a", "ArrowDown", "End", "Enter", "Escape"].flatMap((name) =>
    [{ metaKey: true }, { ctrlKey: true }, { altKey: true }].map(
      (held) => key(documentStandIn.activeElement, name, held).prevented,
    ),
  );
  step("a key held with Command, Control, or Option is the browser's: none moves or is taken", {
    taken: chords.filter(Boolean).length,
    "focus kept": JSON.stringify(describeFocus(view)) === JSON.stringify(before),
  });
  key(documentStandIn.activeElement, "Home");
  const all = key(documentStandIn.activeElement, "End", { shiftKey: true });
  await settle();
  step("Home, then Shift-End: every row held selected, the window at the last", {
    handled: all.prevented,
    drawnSelected: findAll(
      view.container,
      (node) => node.attributes.get("aria-selected") === "true",
    ).length,
    focus: describeFocus(view),
  });

  emit("beforeprint");
  const printing = rowsOf(view).length;
  emit("afterprint");
  step("print draws every row held, and the window again after", {
    "rows while printing": printing,
    "rows after": rowsOf(view).length,
  });

  click(headerButton(view, "n"));
  await settle();
  click(headerButton(view, "n"));
  await settle();
  step("sorted descending: the grid's first rows, its sort said in the header", {
    requests: takeRequests(),
    ...shown(view, { rows: 2 }),
  });
  view.handle.dispose();
  view.container.remove();
}

// ── The live table ─────────────────────────────────────────────
//
// metabrowser.watchFile is the page's: here, a stand-in that records the watch and lets a
// step say the file changed, as a `file.changed` on the page's event stream would.

const fileWatches = [];
function watchFile(file, options) {
  const watch = { file, options, disposed: false };
  fileWatches.push(watch);
  requests.push(`watch ${file} at ${options.generation}`);
  void Promise.resolve().then(() => options.onState?.("live", null));
  return () => {
    watch.disposed = true;
    requests.push(`unwatch ${file}`);
  };
}

/** The file moves to *version*, and its watch says so *times* times. */
function fileChanges(version, times = 1) {
  liveVersion = version;
  for (let n = 0; n < times; n++) {
    for (const watch of fileWatches.filter((item) => !item.disposed)) {
      watch.options.onChange({ path: watch.file, generation: version });
    }
  }
}

function pill(view) {
  const found = find(view.container, hasClass("table-live-pill"));
  return found.hidden ? null : text(found);
}

function flashing(view) {
  return rowsOf(view)
    .filter((tr) => tr.classes.has("table-row-flash"))
    .map((tr) => text(tr.firstChild));
}

function liveShown(view, extra = {}) {
  const page = shown(view, { rows: 10 });
  return {
    requests: takeRequests(),
    pill: pill(view),
    flashing: flashing(view),
    announced: text(find(view.container, (node) => node.attributes.get("aria-live") === "polite")),
    status: page.status,
    notes: page.notes,
    address: page.address,
    rows: page.table === "hidden" ? "hidden" : page.table.rows,
    focus: page.focus,
    ...extra,
  };
}

async function liveTable() {
  sdk.watchFile = watchFile;
  liveVersion = "G1";
  const view = mount("live.csv");
  await ready(view);
  step("live: a table read, its file watched with the generation it read", liveShown(view));

  // A filter half typed in the qty header's menu, not sent, the focus in its field.
  click(headerButton(view, "qty", "table-head-menu"));
  const typed = find(find(view.container, hasClass("table-menu")), hasClass("table-filter-value"));
  typed.focus();
  typed.value = "4";
  fileChanges("G2", 3);
  tick(100);
  await settle();
  const early = takeRequests();
  tick(LIVE_COALESCE);
  await settle();
  const menu = find(view.container, hasClass("table-menu"));
  step("live: three changes in a burst, one read again: a cell changed, a row arrived below", {
    "requests before the window ends": early,
    ...liveShown(view),
    "menu open, its unsent filter kept": menu
      ? find(menu, hasClass("table-filter-value")).value
      : null,
  });
  key(find(menu, hasClass("table-filter-value")), "Escape");
  tick(1000);
  const first = rowsOf(view)[0];
  first.focus();
  key(first, "j");
  key(documentStandIn.activeElement, "Enter");
  await settle();
  takeRequests();
  fileChanges("G3");
  tick(LIVE_COALESCE);
  await settle();
  const record = shown(view).record;
  step("live: the open record, named by position, read again: another row is there now", {
    requests: takeRequests(),
    record,
    notices: findAll(find(view.container, hasClass("table-record")), hasClass("table-notice")).map(
      text,
    ),
  });
  click(find(view.container, hasClass("table-back")));
  await settle();
  takeRequests();
  step("live: back to the table, which was read again behind the record", liveShown(view));

  click(headerButton(view, "qty"));
  await settle();
  click(headerButton(view, "qty"));
  await settle();
  takeRequests();
  view.scroller.scrollTop = 2 * 33;
  const top = rowsOf(view)[0];
  top.focus();
  for (let n = 0; n < 3; n++) {
    key(documentStandIn.activeElement, "j");
  }
  click(find(view.container, hasClass("table-live-pill")));
  fileChanges("G4", 2);
  tick(LIVE_COALESCE);
  await settle();
  step(
    "live: sorted, scrolled two rows down, a row focused, and paused: changes counted, not read",
    {
      scrollTop: view.scroller.scrollTop,
      ...liveShown(view),
    },
  );
  click(find(view.container, hasClass("table-live-pill")));
  tick(LIVE_COALESCE);
  await settle();
  step(
    "live: resumed: rows above and below drawn automatically, scrollTop compensated, focus kept",
    { scrollTop: view.scroller.scrollTop, ...liveShown(view) },
  );

  // Every write to the live region, so a step can say what was announced and how often.
  const announcements = [];
  const region = find(view.container, (node) => node.attributes.get("aria-live") === "polite");
  let owner = Object.getPrototypeOf(region);
  while (owner && !Object.getOwnPropertyDescriptor(owner, "textContent")) {
    owner = Object.getPrototypeOf(owner);
  }
  const regionText = Object.getOwnPropertyDescriptor(owner, "textContent");
  Object.defineProperty(region, "textContent", {
    get: () => regionText.get.call(region),
    set: (value) => {
      announcements.push(value);
      regionText.set.call(region, value);
    },
  });

  // Two rows selected from the top, and a row element marked, so a step can tell it was not drawn again.
  rowsOf(view)[0].focus();
  key(rowsOf(view)[0], "Home");
  key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
  rowsOf(view)[0].kept = true;
  fileChanges("G5");
  tick(LIVE_COALESCE);
  await settle();
  step("live: the file touched, its rows as they were: nothing drawn again, the selection kept", {
    requests: takeRequests(),
    flashing: flashing(view),
    focus: shown(view).focus,
    selected: rowsOf(view)
      .filter((tr) => tr.attributes.get("aria-selected") === "true")
      .map((tr) => text(tr.firstChild)),
    "first row element kept": Boolean(rowsOf(view)[0].kept),
  });

  liveReadMs = 400;
  fileChanges("G6");
  tick(LIVE_COALESCE);
  await settle();
  liveReadMs = 0;
  step("live: a cell changed under the selection, read slowly: the selection stays on its rows", {
    requests: takeRequests(),
    flashing: flashing(view),
    focus: shown(view).focus,
    selected: rowsOf(view)
      .filter((tr) => tr.attributes.get("aria-selected") === "true")
      .map((tr) => text(tr.firstChild)),
  });

  fileChanges("G7");
  tick(LIVE_COALESCE);
  await settle();
  const early7 = takeRequests();
  tick(2 * 400 - LIVE_COALESCE);
  await settle();
  step("live: after a read that took 400 ms, the next waits twice that, not the window", {
    "requests once the window ends": early7,
    "requests at twice the last read": takeRequests(),
  });

  visibility("hidden");
  fileChanges("G8");
  tick(10 * LIVE_COALESCE);
  await settle();
  const whileHidden = takeRequests();
  visibility("visible");
  tick(LIVE_COALESCE);
  await settle();
  step("live: a change while the page is hidden: nothing read until it is shown, then once", {
    "requests while hidden": whileHidden,
    requests: takeRequests(),
    flashing: flashing(view),
  });

  for (const watch of fileWatches.filter((item) => !item.disposed)) {
    watch.options.onState("refused", "too_many_watches");
  }
  const refusedNotes = shown(view).notes;
  for (const watch of fileWatches.filter((item) => !item.disposed)) {
    watch.options.onState("live", null);
  }
  step("live: a watch refused says the table is not following its file, until it is live again", {
    "notes while refused": refusedNotes,
    "notes once live": shown(view).notes,
    pill: pill(view),
  });

  // The focused row's record, open with the keyboard on its own Live control.
  key(documentStandIn.activeElement, "Enter");
  await settle();
  takeRequests();
  const recordPill = find(
    find(view.container, hasClass("table-record")),
    hasClass("table-live-pill"),
  );
  recordPill.focus();
  const recordBody = find(view.container, hasClass("table-record-fields"));
  fileChanges("G9");
  tick(LIVE_COALESCE);
  await settle();
  step("live: a record read again unchanged: not drawn again, the keyboard on its Live control", {
    requests: takeRequests(),
    "record pane drawn again": find(view.container, hasClass("table-record-fields")) !== recordBody,
    focus: documentStandIn.activeElement === recordPill ? "the record's Live control" : "elsewhere",
    "record pill": recordPill.hidden ? null : text(recordPill),
  });
  click(recordPill);
  fileChanges("G10");
  tick(LIVE_COALESCE);
  await settle();
  step("live: the record's Live control pressed: paused there, a change held back", {
    requests: takeRequests(),
    "record pill": text(recordPill),
  });
  click(recordPill);
  tick(LIVE_COALESCE);
  await settle();
  click(find(view.container, hasClass("table-back")));
  await settle();
  takeRequests();

  fileChanges("G11");
  tick(LIVE_COALESCE);
  await settle();
  step("live: the sorted column removed: dropped from the address, with a notice", liveShown(view));

  announcements.splice(0);
  fileChanges("G12");
  tick(LIVE_COALESCE);
  await settle();
  fileChanges("G13");
  tick(LIVE_COALESCE);
  await settle();
  step("live: the file removed: the rows last read kept, and said to be", {
    ...liveShown(view),
    "announced, each time": [...announcements],
  });

  view.handle.dispose();
  step("live: disposed: the watch released", { requests: takeRequests() });
  view.container.remove();
  delete sdk.watchFile;
}

/** The windowed table's first row drawn, and each drawn whose value is not its position. */
function windowShown(view) {
  const drawn = rowsOf(view).map((tr) => tr.childNodes.map((cell) => text(cell)));
  return {
    first: drawn[0]?.join(" | ") ?? null,
    "rows changed": drawn.filter(([at, value]) => at !== value).map((cells) => cells.join(" | ")),
  };
}

async function liveWindowTable() {
  sdk.watchFile = watchFile;
  windowVersion = "W1";
  const view = mount("live-window.csv");
  await ready(view);
  const scrollTo = async (row) => {
    view.scroller.scrollTop = row * 33;
    dispatch(view.scroller, "scroll");
    tick(16);
    await settle();
    tick(16);
    await settle();
  };
  await scrollTo(40);
  step("live window: sixty rows read in pages of ten, scrolled to row 40", {
    requests: takeRequests().length,
    ...windowShown(view),
  });
  windowVersion = "W2";
  for (const watch of fileWatches.filter((item) => !item.disposed)) {
    watch.options.onChange({ path: watch.file, generation: "W2" });
  }
  tick(LIVE_COALESCE);
  await settle();
  step(
    "live window: rows 5 and 45 changed: read again from the start as far as the reader reached",
    {
      requests: takeRequests(),
      ...windowShown(view),
    },
  );
  await scrollTo(0);
  const scrolledUp = { requests: takeRequests(), ...windowShown(view) };
  tick(LIVE_COALESCE);
  await settle();
  step("live window: back at the top: row 5 as read with the rest, nothing stale to read again", {
    "requests as the window arrives": scrolledUp.requests,
    "rows changed as it arrives": scrolledUp["rows changed"],
    requests: takeRequests(),
    ...windowShown(view),
  });
  view.handle.dispose();
  takeRequests();
  view.container.remove();
  delete sdk.watchFile;
}

function liveInvariants() {
  const row = (key, value) => ({ key, cells: { v: value } });
  const before = [row("a", 1), row("b", 2), row("c", 3), row("d", 4)];
  // Rows before and after the reader's place are both merged directly; changed and arrived flash;
  // anchorKey names the surviving anchor row for scrollTop compensation.
  const merged = model.liveMerge({
    before,
    after: [row("n", 0), row("a", 1), row("b", 2), row("c", 30), row("m", 9), row("d", 4)],
    anchor: 2,
  });
  assert.deepEqual(
    merged.rows.map((item) => item.key),
    ["n", "a", "b", "c", "m", "d"],
  );
  assert.deepEqual([merged.changed, merged.arrived, merged.anchorKey], [["c"], ["n", "m"], "c"]);
  // At the top nothing is anchored: anchorKey is null so scrollTop stays at 0.
  assert.equal(
    model.liveMerge({ before, after: [row("n", 0), ...before], anchor: null }).anchorKey,
    null,
  );
  // The anchor row gone: anchorKey falls back to the next surviving row after it.
  const gone = model.liveMerge({
    before,
    after: [row("n", 0), row("a", 1), row("d", 4)],
    anchor: 1,
  });
  assert.deepEqual([gone.anchorKey, gone.removed], ["d", 2]);
  assert.equal(model.livePillText(false, 4), "Live");
  assert.equal(model.livePillText(true, 0), "Paused");
  assert.equal(model.livePillText(true, 1), "Paused · 1 change");
  // B5: liveMerge ignores negative anchor instead of throwing TypeError.
  assert.equal(
    model.liveMerge({ before, after: before, anchor: -1 }).anchorKey,
    null,
    "liveMerge guards negative anchor",
  );
  // A busy source's refusal keeps the rows and says why, as every other refusal does.
  assert.match(model.liveFailure("busy"), /file is busy/);
  assert.match(model.liveFailure(null), /rows last read/);
}

async function placeAndHistory() {
  // The place is written once a pause after the keys stop, never a key press each, so a
  // held key cannot use up the browser's history writes and make it drop the record's
  // push (Chrome ignores history calls past 200 in 10 seconds, WebKit throws past 100 in
  // 30); tests/test_table_view_chrome.py presses on past Chrome's bound.
  const view = mount("long.csv");
  view.scroller.clientHeight = 363;
  await ready(view);
  takeRequests();
  rowsOf(view)[0].focus();
  writes = 0;
  for (let press = 0; press < 150; press++) {
    key(documentStandIn.activeElement, "j");
  }
  await settle();
  const during = writes;
  tick(placeSaveMs - 1);
  const before = writes;
  tick(1);
  step("150 presses of j: no history write while the keys come, one a pause after", {
    "writes while pressing": during,
    "writes just before the pause ends": before,
    "writes after it": writes,
    requests: takeRequests(),
    focus: describeFocus(view),
  });
  const added = entries.length;
  key(documentStandIn.activeElement, "Enter");
  await settle();
  const opened = shown(view, { rows: 0 });
  step("Enter after them: the record's entry pushed, its address the record's", {
    "entries added": entries.length - added,
    "browser's address": location.search,
    title: opened.record?.title,
    requests: takeRequests(),
  });
  const at = position;
  click(find(view.container, hasClass("table-back")));
  await settle();
  const back = shown(view, { rows: 0 });
  step("its Back link: Back, to the grid at the place the keys left", {
    "went back": position === at - 1,
    "browser's address": location.search,
    record: back.record,
    scrollTop: view.scroller.scrollTop,
    focus: back.focus,
  });

  // A push the browser dropped anyway: the record is drawn, and its Back link replaces the
  // table's address rather than going Back, which would leave the table.
  dropPushes = 1;
  key(documentStandIn.activeElement, "Enter");
  await settle();
  const dropped = shown(view, { rows: 0 });
  step("a push the browser dropped: the record drawn, the browser's address unchanged", {
    "shell's address": sdk.navigation.current()?.query,
    "browser's address": location.search,
    title: dropped.record?.title,
    requests: takeRequests(),
  });
  const before2 = { position, entries: entries.length };
  click(find(view.container, hasClass("table-back")));
  await settle();
  const replaced = shown(view, { rows: 0 });
  step("its Back link: the table's address replaces the entry, and Back is not taken", {
    "went back": position !== before2.position,
    "entries added": entries.length - before2.entries,
    "browser's address": location.search,
    record: replaced.record,
    focus: replaced.focus,
  });

  // A new answer to the same question keeps the reader's place by key.
  view.scroller.scrollTop = 100 * 32 + 5;
  dispatch(view.scroller, "scroll");
  tick(16);
  key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
  const kept = {
    scrollTop: view.scroller.scrollTop,
    focus: describeFocus(view),
    selected: findAll(view.container, (node) => node.attributes.get("aria-selected") === "true")
      .length,
  };
  await view.handle.refresh();
  await settle();
  step("refresh: the question asked again, its answer drawn with the place kept by key", {
    requests: takeRequests(),
    before: kept,
    after: {
      scrollTop: view.scroller.scrollTop,
      focus: describeFocus(view),
      selected: findAll(view.container, (node) => node.attributes.get("aria-selected") === "true")
        .length,
    },
  });
  view.handle.dispose();
  view.container.remove();
}

function modelInvariants() {
  const state = model.parseState(
    "sort=score&order=desc&f.active=eq%3Atrue&q=x&cols=name&cols=a%2C+b&plain=1&record=%404",
  );
  const roundTrip = model.stateQuery(state);
  assert.deepEqual(state.cols, ["name", "a, b"]);
  assert.deepEqual(model.rowsParams(state, { limit: 5 }).cols, ["name", "a, b"]);
  // A cursor names its sort, so a new sort or order is a new question, read from its start.
  const resorted = model.withSort(state, "score", "asc");
  assert.equal(model.sameRows(state, resorted), false);
  assert.equal(model.rowsParams(resorted, { limit: 5 }).after, undefined);
  const reference = model.presentCell(
    { ref: { table: "users", key: "k.WzFd", label: "Ada" } },
    undefined,
  );
  const stored = model.presentCell(
    { value: "x", stored: "text" },
    { name: "n", type: "integer", numeric: true },
  );
  const fit = model.fitColumns({
    columns: ["a", "b", "c"],
    widths: { a: 10, b: 10, c: 10 },
    chPx: 8,
    fixedPx: 0,
    padPx: 20,
    available: 210,
    chosen: false,
  });
  const chosen = model.fitColumns({
    columns: ["a", "b", "c"],
    widths: { a: 10, b: 10, c: 10 },
    chPx: 8,
    fixedPx: 0,
    padPx: 20,
    available: 210,
    chosen: true,
  });
  assert.equal(model.stateQuery(model.parseState(roundTrip)), roundTrip);
  // A question's later pages: the last one says whether it is complete and why, and a
  // page from a table that changed under the cursor ends it as `cursor_expired`.
  const firstPage = {
    rows: [{ key: "@1", cells: {} }],
    columns: ["a"],
    next_after: "c1",
    complete: true,
    truncated: false,
    reason: null,
    count: 3,
    count_complete: true,
    generation: "g1",
  };
  const joined = model.joinPage(
    { ...firstPage, rows: [...firstPage.rows] },
    {
      ...firstPage,
      rows: [{ key: "@2", cells: {} }],
      next_after: null,
      complete: false,
      reason: "budget",
      examined: 9,
    },
  );
  assert.deepEqual(
    [joined.rows.length, joined.next_after, joined.complete, joined.reason, joined.examined],
    [2, null, false, "budget", 9],
  );
  const expired = model.joinPage(
    { ...firstPage, rows: [...firstPage.rows] },
    { ...firstPage, rows: [{ key: "@2", cells: {} }], generation: "g2" },
  );
  assert.deepEqual(
    [expired.rows.length, expired.next_after, expired.complete, expired.reason],
    [1, null, false, "cursor_expired"],
  );
  // The header is part of the grid's roving focus: k from the first row onto the focused
  // column's first control, Right across controls, Down to that column's cell.
  const head = { rows: 5, cols: 3, pageRows: 4, heads: 5, headStarts: [0, 2, 4] };
  assert.deepEqual(model.keyStep({ row: 0, col: 1 }, { key: "k" }, head).focus, {
    row: -1,
    col: 2,
  });
  assert.deepEqual(
    model.keyStep({ row: 0, col: -1 }, { key: "ArrowUp", shiftKey: true }, head).action,
    "extend",
  );
  assert.deepEqual(model.keyStep({ row: -1, col: 3 }, { key: "ArrowDown" }, head).focus, {
    row: 0,
    col: 1,
  });
  assert.deepEqual(model.keyStep({ row: -1, col: 4 }, { key: "ArrowRight" }, head).focus, {
    row: -1,
    col: 4,
  });
  assert.equal(model.keyStep({ row: -1, col: 0 }, { key: "Enter" }, head).action, "none");
  assert.equal(model.keyStep({ row: 1, col: -1 }, { key: "k" }, head).focus.row, 0);
  assert.deepEqual(fit.hidden, ["c"]);
  assert.equal(chosen.pinned, true);
  step("the model: an address round trip, cells a delimited file cannot hold, and column fit", {
    "address in":
      "sort=score&order=desc&f.active=eq%3Atrue&q=x&cols=name&cols=a%2C+b&plain=1&record=%404",
    "address out": roundTrip,
    "a column whose name holds a comma": state.cols,
    reference: { kind: reference.kind, text: reference.text, ref: reference.ref },
    "stored type": { text: stored.text, stored: stored.stored, tip: stored.tip },
    "default columns in 210 px": fit,
    "chosen columns in 210 px": chosen,
    "a later page: the question's end, and a changed table's": {
      joined: { rows: joined.rows.length, complete: joined.complete, reason: joined.reason },
      expired: { rows: expired.rows.length, complete: expired.complete, reason: expired.reason },
    },
    "no rows match, said of a scan the budget stopped": [
      model.noMatchText({ ...firstPage, reason: null }),
      model.noMatchText({ ...firstPage, reason: "budget", examined: 4096 }),
    ],
    "window at 1,000 px of 31 px rows": model.windowRange({
      scrollTop: 1000,
      viewport: 310,
      rowHeight: 31,
      overscan: 12,
      total: 600,
    }),
  });
}

async function bounds() {
  // A page bounded in cells carries fewer rows than asked; its `limit` says how many, and
  // the view reads on from `next_after` until it holds the table.
  const paged = mount("paged.csv");
  await ready(paged);
  const whole = shown(paged, { rows: 8 });
  assert.equal(whole.table.drawn, 8);
  // Drawn whole: every row, no spacers, and no row count for rows not drawn.
  assert.deepEqual(whole.table.spacers, []);
  assert.equal(whole.table.rowcount, null);
  step("pages shorter than asked: read on from each cursor, the table drawn whole", {
    requests: takeRequests(),
    ...whole,
  });
  click(headerButton(paged, "n", "table-head-menu"));
  click(
    find(
      find(paged.container, hasClass("table-menu")),
      (node) => node.classes.has("menu-item") && node.textContent === "Hide column",
    ),
  );
  await settle();
  step("a column hidden: the others, one field a parameter, a comma in a name kept", {
    requests: takeRequests(),
    ...shown(paged, { rows: 1 }),
  });
  paged.handle.dispose();
  paged.container.remove();

  // A search the time budget stopped: the matches among the rows it read, in order, and
  // its cursor continues among them.
  const searched = mount("numbers.csv", "q=match");
  searched.scroller.clientHeight = 363;
  await ready(searched);
  step("a search the time budget stopped: the matches it found, said as such", {
    requests: takeRequests(),
    ...shown(searched, { rows: 2 }),
  });
  searched.scroller.scrollTop = 150 * 32;
  dispatch(searched.scroller, "scroll");
  tick(16);
  await settle();
  tick(16);
  const more = shown(searched, { rows: 0 });
  step("scrolled: the next page continues among the rows it read, and ends", {
    requests: takeRequests(),
    status: more.status,
    notes: more.notes,
    rowcount: more.table.rowcount,
  });
  searched.handle.dispose();
  searched.container.remove();

  // A sort the budget could not finish answers no rows: the view says so, not "no rows",
  // and offers the file's order back.
  const sorted = mount("numbers.csv", "sort=n");
  await ready(sorted);
  const refused = shown(sorted);
  assert.equal(refused.empty, null);
  step("a sort the time budget refused: said by its field, the file's order offered", {
    requests: takeRequests(),
    ...refused,
  });
  click(find(sorted.container, hasClass("table-unsort")));
  await settle();
  step("the file's order, chosen: the rows again", {
    requests: takeRequests(),
    ...shown(sorted, { rows: 2 }),
  });
  sorted.handle.dispose();
  sorted.container.remove();

  for (const [file, what] of [
    ["cut.csv", "a file whose rows have more cells than the table reads"],
    ["tall.csv", "a file with more rows than the table reads"],
  ]) {
    const view = mount(file);
    await ready(view);
    step(what, { requests: takeRequests(), ...shown(view, { rows: 1 }) });
    view.handle.dispose();
    view.container.remove();
  }
}

// The structured kind's Table view: a JSON list of mappings, whose record draws each nested
// value with the renderer its view hands the table (structured/index.js passes the
// structured plugin's inline tree; this stand-in writes the value it was given), and a
// JSON list one of whose items is not a mapping: the server offers the Table tab on a
// file that starts as a list of records, and this one is not.
async function recordLists() {
  const drawnTrees = [];
  let released = 0;
  const renderJson = (host, value) => {
    const tree = new Element("div");
    tree.textContent = `tree ${JSON.stringify(value)}`;
    host.append(tree);
    drawnTrees.push(value);
    return {
      dispose() {
        released += 1;
      },
    };
  };
  const view = mount("records.json", "", { renderJson });
  await ready(view);
  step("a JSON list of mappings: a table of its records", {
    requests: takeRequests(),
    ...shown(view),
  });
  const ada = rowsOf(view)[0];
  ada.focus();
  key(ada, "Enter");
  await settle();
  const opened = shown(view, { rows: 0 });
  step("a record: each nested value drawn as a tree, an absent field said", {
    requests: takeRequests(),
    record: opened.record,
    trees: drawnTrees.length,
  });
  assert.equal(drawnTrees.length, 2, "one tree for each nested value of the record");
  key(documentStandIn.activeElement, "Escape");
  await settle();
  step("Back to the table: the trees released", {
    requests: takeRequests(),
    released,
  });
  assert.equal(released, drawnTrees.length, "every tree a record drew is released with it");
  click(headerButton(view, "age"));
  await settle();
  step("a field of values of several types, sorted: numbers, then text", {
    requests: takeRequests(),
    ...shown(view),
  });
  view.handle.dispose();
  view.container.remove();

  const mixed = mount("mixed.json", "", { renderJson });
  await ready(mixed);
  const said = shown(mixed);
  step("a JSON list with an item that is not a mapping: said in place of the table", {
    requests: takeRequests(),
    toolbar: find(mixed.container, hasClass("table-toolbar")).hidden ? "hidden" : "shown",
    notes: said.notes,
    table: said.table,
    links: findAll(mixed.container, hasClass("table-reset")).length,
  });
  mixed.handle.dispose();
  mixed.container.remove();
}

async function recordActionInvariant() {
  const activated = [];
  const view = mount("records.json", "", {
    rowAction: {
      label: "Copy record",
      render(key, originalPosition) {
        const button = new Element("button");
        button.addEventListener("click", () => activated.push([key, originalPosition]));
        return button;
      },
    },
  });
  await ready(view);
  click(headerButton(view, "age"));
  await settle();
  takeRequests();
  const address = sdk.navigation.current();
  const [first, second] = rowsOf(view);
  first.focus();
  key(first, "ArrowDown");
  assert.equal(documentStandIn.activeElement, second);
  const rowCells = second.childNodes.filter(
    (cell) => cell.localName === "th" || cell.localName === "td",
  );
  key(documentStandIn.activeElement, "ArrowRight");
  assert.equal(
    documentStandIn.activeElement.classes.has("table-position"),
    true,
    "first Right from a positional row reaches its position permalink",
  );
  for (let i = 1; i < rowCells.length; i++) {
    key(documentStandIn.activeElement, "ArrowRight");
  }
  const action = second.lastChild.firstElementChild;
  assert.equal(documentStandIn.activeElement, action);
  // Native buttons dispatch a click after an unconsumed Enter. The DOM stand-in
  // delivers the key and its native activation separately.
  assert.equal(key(action, "Enter").prevented, false);
  click(action);
  await settle();
  assert.deepEqual(activated, [["@3", 3]], "the second sorted row copies the third source record");
  assert.deepEqual(sdk.navigation.current(), address, "the action leaves the reader in the grid");
  assert.deepEqual(takeRequests(), [], "activation requests no record detail");
  key(action, "ArrowLeft");
  assert.notEqual(documentStandIn.activeElement, action);
  view.handle.dispose();
  view.container.remove();
}

async function relationshipFilter() {
  const file = "market.db/orders";
  const ref = "people:k.WzFd";
  const via = JSON.stringify([["buyer"], ["id"]]);
  const scoped = new URLSearchParams({ ref, via }).toString();
  for (const malformed of [{ ref, via: "" }, { via }]) {
    const state = model.parseState(new URLSearchParams(malformed).toString());
    assert.equal(model.rowsParams(state, { limit: 200 }).via, malformed.via);
    assert.equal(new URLSearchParams(model.stateQuery(state)).get("via"), malformed.via);
  }
  const respond = (route, params, body) => {
    answers[keyOf(route, params)] = { status: 200, body };
  };
  respond(
    "schema",
    { path: file },
    {
      table: "orders",
      fields: [
        { name: "buyer", title: "Buyer", type: "text", description: "The person who bought it." },
      ],
    },
  );
  respond(
    "card",
    { path: "market.db/people", key: "k.WzFd" },
    {
      label: "Ada Lovelace",
      cells: {},
    },
  );
  const page = { columns: ["buyer"], rows: [], count: 0, count_complete: true, complete: true };
  respond("rows", { path: file, ref, via, limit: 200 }, page);
  respond("rows", { path: file, limit: 200 }, page);

  const schema = [];
  hold = schema;
  const view = mount(file, scoped);
  await settle();
  assert.equal(find(view.container, hasClass("table-open-ref")), null);
  const first = takeRequests();
  assert.deepEqual(first, ["schema?path=market.db%2Forders"]);
  step("during schema loading", { requests: first, hasRelatedLink: false });
  hold = null;
  for (const release of schema) {
    release();
  }
  await ready(view);
  const link = find(view.container, hasClass("table-open-ref"));
  const remove = find(view.container, hasClass("table-chip-remove"));
  assert.equal(text(link), "Ada Lovelace");
  assert.equal(link.dataset.path, "market.db/people");
  const columns = find(view.container, hasClass("table-columns-button"));
  click(columns);
  const menu = find(view.container, hasClass("table-menu"));
  const choice = find(menu, (element) => element.localName === "input");
  const description = choice.attributes.get("aria-description");
  assert.equal(description, "The person who bought it.");
  click(columns);
  step("after the schema resolves", {
    requests: takeRequests(),
    label: text(link.parentNode),
    target: link.dataset.path,
    description,
  });
  click(remove);
  await settle();
  assert.equal(sdk.navigation.current().query, "");
  step("removing the chip clears the scope", { requests: takeRequests(), query: "" });
  view.handle.dispose();
  view.container.remove();
  assert.deepEqual(unrecorded, []);
}

async function recordLinks() {
  const scope = { path: "archive/people", table: "people" };
  const row = { key: "r.ada", cells: { active: true, name: "Ada Lovelace" } };
  const sourcePath = "archive/people/ada.json";
  const respond = (route, params, body) => {
    answers[keyOf(route, { ...scope, ...params })] = { status: 200, body };
  };
  respond(
    "schema",
    {},
    {
      table: scope.table,
      fields: [
        { name: "active", type: "boolean", filterable: true },
        { name: "name", type: "text" },
      ],
    },
  );
  respond(
    "rows",
    { limit: 200 },
    {
      columns: ["active", "name"],
      rows: [row],
      count: 1,
      count_complete: true,
      complete: true,
    },
  );
  respond(
    "record",
    { key: row.key },
    {
      ...row,
      positional: false,
      label: row.cells.name,
      source_path: sourcePath,
      referenced_by: [],
    },
  );
  let openedCatalog = null;
  const catalogAddress = { path: scope.path, query: "table=" };
  // A foreign query value is preserved even when it matches the renderer's template slot.
  const query = "table=people&context=__record__";
  const view = mount(scope.path, query, {
    table: scope.table,
    catalogAddress,
    openCollectionAddress: (target) => {
      openedCatalog = target;
    },
  });
  await ready(view);
  const catalogLink = find(view.container, hasClass("table-catalog-link"));
  assert.equal(catalogLink.getAttribute("href"), sdk.navigation.href(catalogAddress));
  assert.equal(click(catalogLink, { shiftKey: true }).prevented, false);
  assert.equal(openedCatalog, null);
  click(catalogLink);
  assert.deepEqual(openedCatalog, catalogAddress);
  step("return to the folder's table catalog", { href: catalogLink.getAttribute("href") });
  const rowNode = rowsOf(view)[0];
  const rowLink = find(rowNode, hasClass("table-row-link"));
  const filterLink = find(rowNode, hasClass("table-value-filter"));
  assert.ok(filterLink);
  assert.equal(click(rowLink, { metaKey: true }).prevented, false);
  assert.equal(sdk.navigation.current().query, query);
  rowNode.focus();
  key(rowNode, "ArrowRight");
  assert.equal(documentStandIn.activeElement, filterLink);
  key(filterLink, "ArrowRight");
  assert.equal(documentStandIn.activeElement, rowLink);
  key(rowLink, "Enter");
  await settle();
  click(find(view.container, hasClass("table-back")));
  await settle();
  assert.equal(sdk.navigation.current().query, query);
  assert.equal(click(rowLink).prevented, true);
  await settle();
  assert.ok(catalogLink.parentNode.hidden);
  const source = find(view.container, hasClass("table-source-link"));
  assert.equal(
    find(source, hasClass("file-identity-icon")).getAttribute("style"),
    sdk.fileTypeIcon(sourcePath).style,
  );
  const href = rowLink.getAttribute("href");
  assert.equal(href, sdk.navigation.href(sdk.navigation.current()));
  assert.equal(new URLSearchParams(sdk.navigation.current().query).get("record"), row.key);
  step("open the linked name of a keyed row", {
    name: text(rowLink),
    href,
    title: text(find(view.container, hasClass("table-record-title"))),
  });
  assert.equal(click(source, { ctrlKey: true }).prevented, false);
  assert.equal(sdk.navigation.current().path, scope.path);
  assert.equal(click(source).prevented, true);
  assert.equal(sdk.navigation.current().path, sourcePath);
  step("open the record's source file", {
    path: text(source),
    href: source.getAttribute("href"),
    opened: sdk.navigation.current().path,
  });
  view.handle.dispose();
  view.container.remove();

  // A single-table folder opens on the clean address. Its catalog and a
  // sibling table must leave the retained record alone until we return.
  const single = await ready(
    mount(scope.path, "table=people&record=r.ada", {
      table: scope.table,
      catalogAddress: { path: scope.path, query: "catalog=1" },
      live: "external",
    }),
  );
  const title = shown(single).record.title;
  assert.ok(title);
  for (const address of ["catalog=1", "table=other"]) {
    await sdk.navigation.open({ path: scope.path, query: address });
    emit("metabrowser:navigation-fragment");
    await settle();
    assert.equal(shown(single).record.title, title);
  }
  single.handle.suspend();
  await sdk.navigation.open({ path: scope.path });
  single.handle.resume();
  await settle();
  assert.equal(shown(single).record, null);
  assert.equal(shown(single).table.drawn, 1);
  await sdk.navigation.open({ path: scope.path, query: "table=people&record=r.ada" });
  emit("metabrowser:navigation-fragment");
  await settle();
  assert.equal(shown(single).record.title, title);
  single.handle.dispose();
  single.container.remove();
  takeRequests();
  assert.deepEqual(unrecorded, []);
}

async function collectionRefreshInvariant() {
  const originalFetch = sdk.fetchPluginData;
  let generation = 1;
  let disposedValues = 0;
  let mountedValues = 0;
  const reads = [];
  let releaseSchema;
  sdk.fetchPluginData = async (_plugin, route, params) => {
    reads.push(route);
    if (route === "schema" && generation === 4) {
      await new Promise((resolve) => {
        releaseSchema = resolve;
      });
    }
    assert.equal(params.table, route === "card" ? "teams" : "people");
    assert.equal(params.path, route === "card" ? "" : "people");
    const name = generation === 1 ? "Before" : "After";
    const cells = {
      name,
      friend: { ref: { table: "teams", key: "r.team", label: "Team" } },
      nested: { json: { child: true }, preview: '{"child":true}' },
    };
    if (route === "schema") {
      return {
        generation: `G${generation}`,
        table: "people",
        fields: [
          { name: "name", type: "text", sortable: true, description: `Description ${generation}` },
          { name: "friend", type: "text" },
          { name: "nested", type: "json" },
        ],
      };
    }
    if (route === "rows") {
      return {
        generation: `G${generation}`,
        columns: ["name", "friend", "nested"],
        rows: [{ key: "r.ada", cells }],
        count: 1,
        count_complete: true,
        complete: true,
        next_after: null,
      };
    }
    if (route === "record") {
      return {
        generation: `G${generation}`,
        key: "r.ada",
        cells,
        positional: false,
        label: name,
        referenced_by:
          generation >= 3
            ? [{ table: "orders", fields: ["buyer"], to: ["id"], count: 3, count_complete: true }]
            : [],
      };
    }
    if (route === "card") {
      return { label: `Team ${generation}`, cells: {} };
    }
    throw Error(route);
  };
  const query = "table=people&sort=name&order=asc&record=r.ada";
  const view = mount("people", query, {
    table: "people",
    collectionRoot: "",
    renderJson() {
      mountedValues += 1;
      return {
        dispose() {
          disposedValues += 1;
        },
      };
    },
  });
  async function hoverCard() {
    const anchor = find(find(view.container, hasClass("table-record")), hasClass("table-ref"));
    dispatch(anchor, "pointerover");
    tick(1000);
    await settle();
    return tooltips.filter((item) => item.show).at(-1)?.show;
  }
  try {
    await ready(view);
    assert.equal(text(find(view.container, hasClass("table-record-title"))), "Before");
    assert.match(await hoverCard(), /Team 1/);
    reads.length = 0;
    generation = 2;
    await view.handle.refresh({ generation: "G2" });
    await settle();
    assert.equal(text(find(view.container, hasClass("table-record-title"))), "After");
    assert.match(text(find(view.container, hasClass("table-record"))), /Description 2/);
    assert.equal(disposedValues, 1);
    assert.equal(sdk.navigation.current().query, query);
    assert.deepEqual(reads, ["schema", "record", "rows"]);
    assert.match(await hoverCard(), /Team 2/);
    reads.length = 0;
    await view.handle.refresh({ generation: "G2" });
    assert.deepEqual(reads, ["rows"]);
    generation = 3;
    await view.handle.refresh({ generation: "G3" });
    assert.match(text(find(view.container, hasClass("table-record"))), /Description 3/);
    assert.equal(findAll(view.container, hasClass("table-open-ref")).length, 1);
    assert.equal(disposedValues, 2);
    generation = 4;
    const pending = view.handle.refresh({ generation: "G4" });
    await settle();
    view.handle.dispose();
    const mountsAtDisposal = mountedValues;
    releaseSchema();
    await pending;
    assert.equal(mountedValues, mountsAtDisposal);
    assert.equal(disposedValues, mountedValues);
  } finally {
    view.handle.dispose();
    view.container.remove();
    sdk.fetchPluginData = originalFetch;
    tooltips.length = 0;
  }
}

async function liveEdgeRegressions() {
  // Regression checks for A7 (deleted anchor resets sub-row offset to 0) and B6 (liveNotice
  // cleared across N->0 and 0->N live refreshes).
  const originalFetch = sdk.fetchPluginData;
  const originalWatch = sdk.watchFile;
  let currentRows = Array.from({ length: 20 }, (_, i) => ({
    key: `r${i}`,
    cells: { k: `r${i}`, v: i },
  }));
  let failNext = false;
  let onChange = null;
  let gen = "E0";
  sdk.watchFile = (_file, opts) => {
    onChange = opts.onChange;
    void Promise.resolve().then(() => opts.onState?.("live", null));
    return () => {
      onChange = null;
    };
  };
  sdk.fetchPluginData = async (_pluginId, route) => {
    if (route === "schema") {
      return {
        generation: gen,
        fields: [
          { name: "k", type: "text", sortable: true, filterable: true },
          { name: "v", type: "number", sortable: true, filterable: true },
        ],
      };
    }
    if (failNext) {
      throw Object.assign(new Error("fetchPluginData table/rows: 500"), {
        status: 500,
        payload: { error: "boom" },
      });
    }
    return {
      generation: gen,
      columns: ["k", "v"],
      rows: currentRows,
      count: currentRows.length,
      count_complete: true,
      complete: true,
      next_after: null,
    };
  };
  const view = mount("edge.csv");
  try {
    view.scroller.clientHeight = 200;
    await ready(view);
    const firstRow = rowsOf(view)[0];
    const rowH = firstRow?.getBoundingClientRect().height || 32;
    // A7: scroll partially into row r5 (offset = 18px), then delete r5 while inserting a new row
    // above it. Surviving row r6 moves to index 6; scrollTop must align cleanly to 6 * rowH (offset 0).
    view.scroller.scrollTop = 5 * rowH + 18;
    emit("scroll", view.scroller);
    currentRows = [
      { key: "new0", cells: { k: "new0", v: -1 } },
      ...currentRows.filter((row) => row.key !== "r5"),
    ];
    gen = "E1";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE);
    await settle();
    assert.equal(
      view.scroller.scrollTop,
      6 * rowH,
      "A7: fallback to surviving anchorKey resets deleted row's sub-row pixel offset to 0",
    );

    // B6: live refresh fails (sets liveNotice warning), then succeeds with 0 rows (N -> 0):
    // stale liveNotice failure banner must clear and live aria region must not re-announce count.
    failNext = true;
    gen = "E2";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE);
    await settle();
    assert.ok(
      shown(view).notes.some((n) => n.includes("rows last read")),
      "B6 setup: failed live refresh displays failure banner",
    );
    const liveNode = find(view.container, (node) => node.attributes.get("aria-live") === "polite");
    const announcedOnFail = text(liveNode);
    failNext = false;
    currentRows = [];
    gen = "E3";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE);
    await settle();
    assert.equal(
      shown(view).notes.some((n) => n.includes("rows last read")),
      false,
      "B6: successful N->0 live refresh clears stale liveNotice failure banner",
    );
    assert.equal(
      text(liveNode),
      announcedOnFail,
      "B6: successful N->0 live refresh keeps kept.live=true (no spurious count announcement)",
    );

    // D7: Pause invalidates both queued coalescing timers and in-flight live reads,
    // retaining dirty state for one coalesced read on Resume, while explicit manual
    // refresh remains independent.
    currentRows = Array.from({ length: 5 }, (_, index) => ({
      key: `d7-${index}`,
      original_position: index,
      cells: { name: `row-${index}` },
    }));
    gen = "D7-0";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE);
    await settle();
    view.scroller.scrollTop = 170;
    const pill = find(view.container, hasClass("table-live-pill"));
    assert.ok(pill, "D7 setup: live pill is mounted");

    // 1. Pause BEFORE the coalescing timer fires: prepend a row, fire onChange, click Pause
    //    before LIVE_COALESCE elapses, then advance timers. Row count and scrollTop must NOT move!
    currentRows = [
      { key: "d7-pre1", original_position: 5, cells: { name: "prepended-1" } },
      ...currentRows,
    ];
    gen = "D7-1";
    onChange?.({ path: "edge.csv", generation: gen });
    click(pill);
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.equal(rowsOf(view).length, 5, "D7: queued live timer must not update rows while paused");
    assert.equal(
      view.scroller.scrollTop,
      170,
      "D7: queued live timer must not shift scrollTop while paused",
    );
    assert.match(text(pill), /^Paused/, "D7: pill remains Paused");

    // 2. Further notifications while paused accumulate dirty state, then Resume coalesces
    //    into one live read.
    currentRows = [
      { key: "d7-pre2", original_position: 6, cells: { name: "prepended-2" } },
      ...currentRows,
    ];
    gen = "D7-2";
    onChange?.({ path: "edge.csv", generation: gen });
    onChange?.({ path: "edge.csv", generation: "D7-2b" });
    click(pill); // Resume
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.equal(
      rowsOf(view).length,
      7,
      "D7: Resume coalesces retained dirty changes into one read",
    );

    // 3. Pause DURING an in-flight live read: hold the rows fetch, click Pause, then resolve
    //    the fetch with another prepended row. It must NOT commit rows or shift scrollTop.
    const topBeforeInflight = view.scroller.scrollTop;
    let releaseInflight = null;
    const prevFetch = sdk.fetchPluginData;
    sdk.fetchPluginData = (pluginName, route, params, options) => {
      if (route === "rows" && releaseInflight === null) {
        return new Promise((resolve) => {
          releaseInflight = () => resolve(prevFetch(pluginName, route, params, options));
        });
      }
      return prevFetch(pluginName, route, params, options);
    };
    currentRows = [
      { key: "d7-pre3", original_position: 7, cells: { name: "prepended-3" } },
      ...currentRows,
    ];
    gen = "D7-3";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE * 2);
    assert.equal(typeof releaseInflight, "function", "D7: in-flight live read started");
    click(pill); // Pause while request is in flight
    releaseInflight();
    sdk.fetchPluginData = prevFetch;
    await settle();
    assert.equal(
      rowsOf(view).length,
      7,
      "D7: in-flight live read must not commit rows after Pause",
    );
    assert.equal(
      view.scroller.scrollTop,
      topBeforeInflight,
      "D7: in-flight live read must not move scrollTop after Pause",
    );

    // 4. Explicit manual refresh while paused still updates independently and keeps pill Paused.
    await view.handle.refresh();
    await settle();
    assert.equal(
      rowsOf(view).length,
      8,
      "D7: explicit manual refresh succeeds independently while paused",
    );
    assert.match(text(pill), /^Paused/, "D7: explicit manual refresh keeps live scheduler paused");

    // A1: Pause -> Resume while an earlier live read is still settling must NOT drop refreshAgain.
    click(pill); // Resume (no dirty changes yet)
    await settle();
    let releaseA1 = null;
    let a1RowsReads = 0;
    const baseFetch = sdk.fetchPluginData;
    sdk.fetchPluginData = (pluginName, route, params, options) => {
      if (route === "rows") {
        a1RowsReads += 1;
        if (a1RowsReads === 1) {
          return new Promise((resolve) => {
            releaseA1 = () => resolve(baseFetch(pluginName, route, params, options));
          });
        }
      }
      return baseFetch(pluginName, route, params, options);
    };
    currentRows = [{ key: "a1-new", cells: { k: "a1-new", v: 99 } }, ...currentRows];
    gen = "A1-1";
    onChange?.({ path: "edge.csv", generation: gen });
    tick(LIVE_COALESCE * 2);
    assert.equal(a1RowsReads, 1, "A1: initial live read in flight");
    click(pill); // Pause (bumps liveEpoch, marks liveDirty)
    click(pill); // Resume while first read is still settling
    tick(LIVE_COALESCE * 2); // Fires liveRefresh() -> sets refreshAgain = true
    releaseA1(); // First read settles with superseded epoch
    await settle();
    tick(LIVE_COALESCE * 4); // Rescheduled follow-up live read must run
    await settle();
    sdk.fetchPluginData = baseFetch;
    assert.equal(a1RowsReads, 2, "A1: resumed live read runs after superseded read settles");
    assert.equal(rowsOf(view).length, 9, "A1: resumed live read commits updated rows");

    // A2: Pause during questionMoved() aborts schema fetch and commits neither schema nor rows.
    let a2OnChange = null;
    let a2SchemaAborted = false;
    let releaseA2Schema = null;
    let a2SchemaCount = 0;
    let a2RowsCount = 0;
    const prevWatchA2 = sdk.watchFile;
    sdk.watchFile = (_file, opts) => {
      a2OnChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        a2OnChange = null;
      };
    };
    sdk.fetchPluginData = (_pluginId, route, _params, options) => {
      if (route === "schema") {
        a2SchemaCount += 1;
        if (a2SchemaCount === 1) {
          return Promise.resolve({
            generation: "A2-0",
            fields: [
              { name: "k", type: "text", sortable: true },
              { name: "v", type: "number", sortable: true },
            ],
          });
        }
        return new Promise((resolve) => {
          options?.signal?.addEventListener("abort", () => {
            a2SchemaAborted = true;
          });
          releaseA2Schema = () =>
            resolve({
              generation: "A2-1",
              fields: [{ name: "k", type: "text", sortable: true }],
            });
        });
      }
      a2RowsCount += 1;
      if (a2RowsCount === 1) {
        return Promise.resolve({
          generation: "A2-0",
          columns: ["k", "v"],
          rows: [
            { key: "r1", cells: { k: "a", v: 1 } },
            { key: "r2", cells: { k: "b", v: 2 } },
          ],
          count: 2,
          count_complete: true,
          complete: true,
          next_after: null,
        });
      }
      return Promise.resolve({
        generation: "A2-1",
        columns: ["k"],
        rows: [
          { key: "r1", cells: { k: "a" } },
          { key: "r2", cells: { k: "b" } },
          { key: "r3", cells: { k: "c" } },
        ],
        count: 3,
        count_complete: true,
        complete: true,
        next_after: null,
      });
    };
    const viewA2 = mount("edge-a2.csv", "sort=v&order=asc");
    try {
      await ready(viewA2);
      const pillA2 = find(viewA2.container, hasClass("table-live-pill"));
      a2OnChange?.({ path: "edge-a2.csv", generation: "A2-1" });
      tick(LIVE_COALESCE * 2);
      await settle();
      assert.equal(typeof releaseA2Schema, "function", "A2: questionMoved schema fetch in flight");
      click(pillA2); // Pause while schema fetch is in flight
      assert.equal(a2SchemaAborted, true, "A2: Pause aborts in-flight live schema fetch");
      releaseA2Schema();
      await settle();
      assert.equal(
        viewA2.handle.state().sort,
        "v",
        "A2: paused schema response must not mutate state",
      );
      assert.equal(rowsOf(viewA2).length, 2, "A2: paused questionMoved must not commit rows");
    } finally {
      viewA2.handle.dispose();
      viewA2.container.remove();
      sdk.watchFile = prevWatchA2;
      sdk.fetchPluginData = baseFetch;
    }

    // B1: Live refresh must neither abort an in-flight user filter load nor supersede an initial showRecord.
    let b1OnChange = null;
    let userFilterAborted = false;
    let releaseUserFilter = null;
    let releaseRecord = null;
    let recordReads = 0;
    const prevWatchB1 = sdk.watchFile;
    sdk.watchFile = (_file, opts) => {
      b1OnChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        b1OnChange = null;
      };
    };
    sdk.fetchPluginData = (_pluginId, route, params, options) => {
      if (route === "schema") {
        return Promise.resolve({
          generation: "B1-0",
          fields: [{ name: "k", type: "text", sortable: true, filterable: true }],
        });
      }
      if (route === "record") {
        recordReads += 1;
        return new Promise((resolve) => {
          releaseRecord = () =>
            resolve({
              key: params.key,
              positional: false,
              cells: { k: "cherry" },
              referenced_by: [],
            });
        });
      }
      if (params.q === "cherry" && releaseUserFilter === null) {
        return new Promise((resolve) => {
          options?.signal?.addEventListener("abort", () => {
            userFilterAborted = true;
          });
          releaseUserFilter = () =>
            resolve({
              generation: "B1-0",
              columns: ["k"],
              rows: [{ key: "r-cherry", cells: { k: "cherry" } }],
              count: 1,
              count_complete: true,
              complete: true,
              next_after: null,
            });
        });
      }
      return Promise.resolve({
        generation: "B1-0",
        columns: ["k"],
        rows: [
          { key: "r-apple", cells: { k: "apple" } },
          { key: "r-banana", cells: { k: "banana" } },
          { key: "r-cherry", cells: { k: "cherry" } },
        ],
        count: 3,
        count_complete: true,
        complete: true,
        next_after: null,
      });
    };
    const viewB1 = mount("edge-b1.csv");
    try {
      await ready(viewB1);
      const pillB1 = find(viewB1.container, hasClass("table-live-pill"));
      const searchB1 = find(viewB1.container, hasClass("table-search"));
      // Queue a live change, then start a user filter before the coalescing timer fires.
      b1OnChange?.({ path: "edge-b1.csv", generation: "B1-1" });
      searchB1.value = "cherry";
      dispatch(searchB1, "input");
      tick(260); // Debounced search fires user loadRows()
      assert.equal(typeof releaseUserFilter, "function", "B1a: user filter request in flight");
      tick(LIVE_COALESCE); // Live timer fires while user filter is in flight
      assert.equal(userFilterAborted, false, "B1a: live refresh must not abort user filter load");
      click(pillB1); // Pause while user filter is still in flight
      releaseUserFilter();
      await settle();
      assert.equal(
        rowsOf(viewB1).length,
        1,
        "B1a: user filter commits its own rows even after Pause",
      );
      assert.equal(text(rowsOf(viewB1)[0]), "cherry");

      // B1b: Resume, open a record, let live refresh fire before record resolves, then Pause.
      click(pillB1); // Resume
      await settle();
      rowsOf(viewB1)[0].focus();
      key(rowsOf(viewB1)[0], "Enter");
      assert.equal(recordReads, 1, "B1b: initial showRecord in flight");
      b1OnChange?.({ path: "edge-b1.csv", generation: "B1-2" });
      tick(LIVE_COALESCE * 2);
      assert.equal(
        recordReads,
        1,
        "B1b: live refresh must not supersede in-flight initial showRecord",
      );
      click(pillB1); // Pause while initial showRecord is still in flight
      releaseRecord();
      await settle();
      const recordPaneB1 = find(viewB1.container, hasClass("table-record"));
      assert.equal(recordPaneB1.hidden, false, "B1b: record pane stays visible");
      assert.match(
        text(recordPaneB1),
        /cherry/,
        "B1b: initial showRecord renders cleanly after Pause",
      );
    } finally {
      viewB1.handle.dispose();
      viewB1.container.remove();
      sdk.watchFile = prevWatchB1;
      sdk.fetchPluginData = baseFetch;
    }
  } finally {
    view.handle.dispose();
    view.container.remove();
    sdk.fetchPluginData = originalFetch;
    if (originalWatch) {
      sdk.watchFile = originalWatch;
    } else {
      delete sdk.watchFile;
    }
  }
}

async function tableErgonomicsAndResilienceInvariants() {
  // 1. Model: withoutFilter clears via; multi-filter per field; filterable gating;
  //    url/uri and list cell presentation; liveFailure codes; joinPage upgrades;
  //    consistent empty budget messaging; columnWidths extras; CSV/JSON export.
  const refViaState = model.parseState(
    `ref=people%3Ak1&via=${encodeURIComponent(JSON.stringify([["buyer"], ["id"]]))}&f.age=ge%3A18&f.age=lt%3A65&q=ada`,
  );
  assert.equal(refViaState.filters.length, 2, "multi-filter on one field preserved by parseState");
  assert.deepEqual(model.rowsParams(refViaState, { limit: 50 })["f.age"], ["ge:18", "lt:65"]);
  assert.equal(
    model.stateQuery(refViaState),
    `q=ada&f.age=ge%3A18&f.age=lt%3A65&ref=people%3Ak1&via=${encodeURIComponent(JSON.stringify([["buyer"], ["id"]]))}`,
  );
  const replacedGe = model.withFilter(refViaState, { field: "age", op: "ge", value: "21" });
  assert.deepEqual(
    replacedGe.filters.map((f) => `${f.op}:${f.value}`),
    ["lt:65", "ge:21"],
    "withFilter replaces only identical (field, op)",
  );
  const removedLt = model.withoutFilter(replacedGe, "age", "lt", "65");
  assert.deepEqual(
    removedLt.filters.map((f) => `${f.op}:${f.value}`),
    ["ge:21"],
    "withoutFilter removes one specific filter chip",
  );
  const clearedAll = model.withoutFilter(refViaState);
  assert.equal(clearedAll.ref, null);
  assert.equal(clearedAll.via, undefined, "withoutFilter() clears via alongside ref");
  assert.equal(clearedAll.q, "");
  assert.equal(clearedAll.filters.length, 0);

  // filterable gating on boolean and enum cells
  const nonFilterableBool = model.presentCell(true, {
    name: "flag",
    type: "boolean",
    filterable: false,
  });
  assert.equal(nonFilterableBool.filter, null, "non-filterable boolean has no click filter");
  const filterableEnum = model.presentCell("open", {
    name: "status",
    type: "text",
    enum: ["open", "closed"],
    filterable: true,
  });
  assert.deepEqual(filterableEnum.filter, { field: "status", op: "eq", value: "open" });
  const unfilterableEnum = model.presentCell("open", {
    name: "status",
    type: "text",
    enum: ["open", "closed"],
    filterable: false,
  });
  assert.equal(unfilterableEnum.filter, null);

  // URL / URI safe href and scalar list items
  const safeUrl = model.presentCell("https://example.com/path", {
    name: "site",
    type: "text",
    format: "url",
  });
  assert.equal(safeUrl.href, "https://example.com/path");
  const unsafeUrl = model.presentCell("javascript:alert(1)", {
    name: "site",
    type: "text",
    format: "uri",
  });
  assert.equal(unsafeUrl.href, null, "unsafe URL schemes never become href");
  const listCell = model.presentCell(
    { json: ["alpha", "beta"], preview: '["alpha","beta"]' },
    { name: "tags", type: "text", list: true, filterable: true },
  );
  assert.equal(listCell.kind, "list");
  assert.deepEqual(listCell.items, ["alpha", "beta"]);

  // liveFailure covers SQLite source_busy
  assert.match(model.liveFailure("source_busy"), /busy/);

  // joinPage upgrades count_complete on final complete page and accumulates skipped
  const joinedFinal = model.joinPage(
    {
      rows: [{ key: "1", cells: {} }],
      columns: ["a"],
      next_after: "c1",
      complete: false,
      truncated: false,
      count: 1,
      count_complete: false,
      skipped: 2,
      generation: "g1",
    },
    {
      rows: [{ key: "2", cells: {} }],
      columns: ["a"],
      next_after: null,
      complete: true,
      truncated: false,
      count: null,
      count_complete: false,
      skipped: 3,
      generation: "g1",
    },
  );
  assert.equal(joinedFinal.count_complete, true);
  assert.equal(joinedFinal.count, 2);
  assert.equal(joinedFinal.skipped, 5);

  // Consistent budget-paused empty messaging (never contradicts itself)
  const emptyBudgetPage = {
    rows: [],
    columns: ["a"],
    next_after: "c2",
    complete: false,
    truncated: false,
    reason: "budget",
    count: 50,
    count_complete: true,
    examined: 8192,
  };
  assert.equal(model.countText(emptyBudgetPage, true), "0 matches in first 8,192 rows");
  assert.deepEqual(model.pageNotes(emptyBudgetPage), []);
  assert.equal(model.noMatchText(emptyBudgetPage), "No matches among the first 8,192 rows.");

  // columnWidths accounts for missing, stored, and truncation ellipsis
  const wide = model.columnWidths(
    ["ref", "typed", "cut"],
    [
      {
        key: "1",
        cells: {
          ref: { ref: { table: "t", key: "k", label: "abc", missing: true } },
          typed: { value: "123", stored: "text" },
          cut: { text: "1234567890", length: 50 },
        },
      },
    ],
    [
      { name: "ref", type: "text" },
      { name: "typed", type: "integer" },
      { name: "cut", type: "text" },
    ],
  );
  assert.ok(wide.widths.ref >= 12, "missing badge adds column width");
  assert.ok(wide.widths.typed >= 9, "stored badge adds column width");
  assert.ok(wide.widths.cut >= 11, "truncation ellipsis adds column width");
  assert.equal(wide.lines, 2);

  // Truncated O(limit) JSON text preview without fabricated exact length
  const truncatedView = model.presentCell(
    { text: '[{"idx":0,"vals":[0,1]}', truncated: true },
    { name: "payload", type: "json" },
  );
  assert.equal(truncatedView.kind, "text");
  assert.equal(truncatedView.truncated, true);
  assert.equal(truncatedView.cut, null);
  assert.equal(truncatedView.size, null);
  assert.ok(
    truncatedView.tip?.includes("Truncated; the record shows more"),
    "truncated cell tooltip names truncation without fabricating a character count",
  );
  const truncWidth = model.columnWidths(
    ["payload"],
    [{ key: "1", cells: { payload: { text: "1234567890", truncated: true } } }],
    [{ name: "payload", type: "json" }],
  );
  assert.ok(truncWidth.widths.payload >= 11, "truncated ellipsis adds column width");
  assert.equal(truncWidth.lines, 2);

  // CSV and JSON exports
  const expFields = [
    { name: "a", type: "text" },
    { name: "b", type: "integer", numeric: true },
  ];
  const expRows = [{ key: "1", cells: { a: 'hello, "world"', b: 42 } }];
  assert.equal(model.rowsCsv(["a", "b"], expRows, expFields), 'a,b\n"hello, ""world""",42\n');
  assert.deepEqual(JSON.parse(model.rowsJson(["a", "b"], expRows, expFields)), [
    { a: 'hello, "world"', b: 42 },
  ]);

  // 2. View: external live mode skips watchFile; auto-continuing bounded search + Stop/Resume;
  //    rich cells (URL + list chips), filterForm boolean/enum/valueless/contains, Clear all,
  //    Columns menu quick filter + checkbox sync, record Prev/Next/body/diagnostics/table_label/blob,
  //    live record error preservation & Pause abort, Space/Escape/Shift+Click selection,
  //    unfiltered Retry button, and aria-colindex omission when no columns hidden.
  const originalFetch = sdk.fetchPluginData;
  const originalWatch = sdk.watchFile;
  const originalClipboard = pageWindow.navigator;
  let watchCalls = 0;
  let copiedPayloads = [];
  pageWindow.navigator = {
    clipboard: {
      writeText: async (value) => {
        copiedPayloads.push(value);
      },
    },
  };
  sdk.watchFile = (_file, opts) => {
    watchCalls += 1;
    void Promise.resolve().then(() => opts.onState?.("live", null));
    return () => {};
  };

  try {
    // 2a. live: "external" skips watchFile; unfiltered load failure renders Retry button
    let failInitial = true;
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return {
          generation: "R1",
          table: "items",
          fields: [
            { name: "id", type: "text", key: true, sortable: true, filterable: true },
            { name: "site", type: "text", format: "url", filterable: false },
            { name: "tags", type: "text", list: true, filterable: true },
            { name: "flag", type: "boolean", filterable: true },
            {
              name: "state",
              type: "text",
              enum: ["draft", "published"],
              filterable: true,
            },
            { name: "data", type: "json", filterable: true },
            { name: "raw", type: "blob", filterable: false },
          ],
        };
      }
      if (route === "rows") {
        if (failInitial) {
          throw Object.assign(new Error("boom"), { status: 500, payload: { error: "temporary" } });
        }
        return {
          generation: "R1",
          columns: ["id", "site", "tags", "flag", "state", "data", "raw"],
          searched: ["id", "tags"],
          rows: [
            {
              key: "r1",
              cells: {
                id: "r1",
                site: "https://example.com/1",
                tags: { json: ["fast", "clean"], preview: '["fast","clean"]' },
                flag: true,
                state: "published",
                data: { json: { a: 1 }, preview: '{"a":1}' },
                raw: { blob: "AQID", hex: "010203", length: 10 },
              },
            },
            {
              key: "r2",
              cells: {
                id: "r2",
                site: "https://example.com/2",
                tags: { json: ["extra"], preview: '["extra"]' },
                flag: false,
                state: "draft",
                data: { json: { a: 2 }, preview: '{"a":2}' },
                raw: { blob: "BAUG", hex: "040506", length: 10 },
              },
            },
          ],
          count: 2,
          count_complete: true,
          complete: true,
          next_after: null,
        };
      }
      if (route === "record") {
        return {
          generation: "R1",
          key: "r1",
          positional: false,
          label: "Record One",
          body_markdown: "# Notes\n\nBody paragraph.",
          field_diagnostics: { state: ["Recommended value is active."] },
          cells: {
            id: "r1",
            site: "https://example.com/1",
            tags: { json: ["fast", "clean"], preview: '["fast","clean"]' },
            flag: true,
            state: "published",
            data: { json: { a: 1 }, preview: '{"a":1}' },
            raw: { blob: "AQID", hex: "010203", length: 10 },
          },
          referenced_by: [
            {
              table: "org/orders/v1",
              table_label: "Orders",
              fields: ["item_id"],
              to: ["id"],
              count: 4,
              count_complete: true,
            },
          ],
        };
      }
      throw new Error(`unexpected ${route}`);
    };

    const extView = mount("ext.csv", "", {
      live: "external",
      rowAction: {
        label: "Copy",
        render: () => new Element("button"),
      },
    });
    await ready(extView);
    const retryBtn = find(extView.container, hasClass("table-retry"));
    assert.ok(retryBtn, "unfiltered failure shows Retry button");
    assert.equal(text(retryBtn), "Retry");
    failInitial = false;
    click(retryBtn);
    await settle();
    assert.equal(watchCalls, 0, 'live: "external" skips watchFile');
    assert.equal(rowsOf(extView).length, 2, "Retry recovers and draws rows");

    // Check aria-colindex omitted on rowAction when fit.hidden.length === 0
    const actionTh = find(
      extView.container,
      (n) => n.localName === "th" && n.classes.has("table-action-cell"),
    );
    assert.equal(
      actionTh.attributes.get("aria-colindex"),
      undefined,
      "no standalone aria-colindex when no columns hidden",
    );

    // Check search tooltip surfaces page.searched
    const searchInput = find(extView.container, hasClass("table-search"));
    assert.equal(searchInput.dataset.tipText, "Searches id, tags");

    // Check URL link and list chips in grid
    const urlLink = find(extView.container, hasClass("table-url"));
    assert.ok(urlLink);
    assert.equal(urlLink.getAttribute("href"), "https://example.com/1");
    assert.equal(urlLink.getAttribute("target"), "_blank");
    const listChips = findAll(extView.container, hasClass("table-list-chip"));
    assert.equal(listChips.length, 3);
    assert.equal(listChips[0].dataset.filterOp, "contains");

    // Check Space toggles row selection, Escape clears it, Shift+Click selects range
    const [row0, row1] = rowsOf(extView);
    row0.focus();
    key(row0, " ");
    assert.equal(row0.attributes.get("aria-selected"), "true", "Space selects focused row");
    key(row0, "Escape");
    assert.equal(row0.attributes.get("aria-selected"), undefined, "Escape clears row selection");
    click(row1, { shiftKey: true });
    assert.equal(row0.attributes.get("aria-selected"), "true", "Shift+Click selects range start");
    assert.equal(row1.attributes.get("aria-selected"), "true", "Shift+Click selects range end");
    assert.equal(find(extView.container, hasClass("table-record")).hidden, true);

    // Check toolbar Copy/Export menu
    const exportBtn = find(extView.container, hasClass("table-export-button"));
    click(exportBtn);
    const expMenu = find(extView.container, hasClass("table-menu"));
    const copyJsonBtn = findAll(expMenu, hasClass("menu-item")).find((b) =>
      text(b).includes("JSON"),
    );
    assert.ok(copyJsonBtn);
    copiedPayloads = [];
    click(copyJsonBtn);
    await settle();
    assert.equal(copiedPayloads.length, 1);
    assert.equal(JSON.parse(copiedPayloads[0]).length, 2);

    // Check filterForm ergonomics for boolean, enum, json, list
    click(headerButton(extView, "flag", "table-head-menu"));
    let fmenu = find(extView.container, hasClass("table-menu"));
    let fops = find(fmenu, hasClass("table-filter-op")).options.map((o) =>
      o.attributes.get("value"),
    );
    assert.deepEqual(fops, ["eq", "ne", "null", "notnull"], "boolean hides order & contains ops");
    const boolSelect = find(
      fmenu,
      (n) => n.localName === "select" && n.classes.has("table-filter-value"),
    );
    assert.ok(boolSelect && !boolSelect.hidden, "boolean renders select for eq/ne");
    const opSel = find(fmenu, hasClass("table-filter-op"));
    opSel.value = "null";
    dispatch(opSel, "change");
    assert.equal(boolSelect.hidden, true, "valueless op hides select control");
    click(headerButton(extView, "flag", "table-head-menu"));

    click(headerButton(extView, "state", "table-head-menu"));
    fmenu = find(extView.container, hasClass("table-menu"));
    const enumSelect = find(
      fmenu,
      (n) => n.localName === "select" && n.classes.has("table-filter-value"),
    );
    assert.deepEqual(
      enumSelect.options.map((o) => o.attributes.get("value")),
      ["draft", "published"],
      "enum renders select of allowed options",
    );
    click(headerButton(extView, "state", "table-head-menu"));

    click(headerButton(extView, "data", "table-head-menu"));
    fmenu = find(extView.container, hasClass("table-menu"));
    fops = find(fmenu, hasClass("table-filter-op")).options.map((o) => o.attributes.get("value"));
    assert.deepEqual(fops, ["eq", "ne", "null", "notnull"], "json hides order & contains ops");
    click(headerButton(extView, "data", "table-head-menu"));

    click(headerButton(extView, "tags", "table-head-menu"));
    fmenu = find(extView.container, hasClass("table-menu"));
    fops = find(fmenu, hasClass("table-filter-op")).options.map((o) => o.attributes.get("value"));
    assert.ok(fops.includes("contains"), "list field enables contains operator");
    // Horizontal scroll closes open header menu
    extView.scroller.scrollLeft = 40;
    dispatch(extView.scroller, "scroll");
    assert.equal(
      find(extView.container, hasClass("table-menu")),
      null,
      "horizontal scroll closes header menu",
    );

    // Record inspector: Prev/Next, Copy record, per-field Copy, blob note, diagnostics, body, table_label
    click(row0);
    await settle();
    const rec = find(extView.container, hasClass("table-record"));
    assert.equal(rec.hidden, false);
    assert.ok(find(rec, hasClass("table-record-prev")).attributes.get("disabled"));
    assert.equal(find(rec, hasClass("table-record-next")).attributes.get("disabled"), undefined);
    assert.ok(find(rec, hasClass("table-record-copy")));
    assert.ok(findAll(rec, hasClass("table-record-copy-field")).length >= 5);
    assert.match(text(rec), /Showing the first 3 of 10 bytes\./, "blob truncation note shown");
    assert.match(
      text(find(rec, hasClass("table-record-diagnostic"))),
      /Recommended value is active\./,
      "per-field diagnostic shown",
    );
    assert.match(
      text(find(rec, hasClass("table-record-body"))),
      /Body paragraph\./,
      "body_markdown rendered",
    );
    assert.match(
      text(find(rec, hasClass("table-record-backref"))),
      /^Orders \(item_id\): 4/,
      "table_label preferred over raw table id in Referenced by",
    );
    extView.handle.dispose();
    extView.container.remove();

    // 2b. Demand-driven auto-continuing bounded search + Stop + Resume
    let sliceCount = 0;
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return {
          generation: "S1",
          fields: [{ name: "txt", type: "text", sortable: true, filterable: true }],
        };
      }
      if (route === "rows") {
        sliceCount += 1;
        if (sliceCount < 3) {
          return {
            generation: "S1",
            columns: ["txt"],
            rows: [],
            next_after: `c${sliceCount}`,
            complete: false,
            truncated: false,
            reason: "budget",
            count: 0,
            count_complete: false,
            examined: sliceCount * 8192,
          };
        }
        return {
          generation: "S1",
          columns: ["txt"],
          rows: [{ key: "@16400", cells: { txt: "found needle" } }],
          next_after: null,
          complete: true,
          truncated: false,
          reason: null,
          count: 1,
          count_complete: true,
          examined: 16400,
        };
      }
      throw new Error(route);
    };
    const scanView = mount("deep.db/notes", "q=needle", { live: "external" });
    await ready(scanView);
    assert.equal(sliceCount, 1);
    assert.ok(
      find(scanView.container, hasClass("table-stop-scan")),
      "auto-scan shows Stop button while continuing",
    );
    assert.match(
      text(find(scanView.container, hasClass("table-scan-count"))),
      /8,192 rows checked/,
    );
    tick(20);
    await settle();
    tick(20);
    await settle();
    assert.equal(sliceCount, 3, "auto-scan automatically continues until matches arrive");
    assert.equal(rowsOf(scanView).length, 1);
    assert.equal(find(scanView.container, hasClass("table-stop-scan")), null);
    assert.equal(find(scanView.container, hasClass("table-continue")), null);
    scanView.handle.dispose();
    scanView.container.remove();

    // Stop button halts auto-scan and offers Resume
    let stopSlices = 0;
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return {
          generation: "S2",
          fields: [{ name: "txt", type: "text", filterable: true }],
        };
      }
      stopSlices += 1;
      return {
        generation: "S2",
        columns: ["txt"],
        rows: [],
        next_after: `c${stopSlices}`,
        complete: false,
        truncated: false,
        reason: "budget",
        count: 0,
        count_complete: false,
        examined: stopSlices * 8192,
      };
    };
    const stopView = mount("deep2.db/notes", "q=missing", { live: "external" });
    await ready(stopView);
    const stopBtn = find(stopView.container, hasClass("table-stop-scan"));
    assert.ok(stopBtn);
    click(stopBtn);
    tick(100);
    await settle();
    assert.equal(stopSlices, 1, "Stop halts further auto-scan slices");
    assert.equal(
      text(find(stopView.container, hasClass("table-continue"))),
      "Continue search",
      "Stopped scan offers Continue search Resume button",
    );
    stopView.handle.dispose();
    stopView.container.remove();

    // 2c. Live record refresh preserves rendered record on transient error & cancels on Pause
    let onLiveRecChange = null;
    let recCalls = 0;
    let failLiveRec = false;
    sdk.watchFile = (_file, opts) => {
      onLiveRecChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        onLiveRecChange = null;
      };
    };
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return {
          generation: "LR1",
          fields: [{ name: "name", type: "text", filterable: true }],
        };
      }
      if (route === "rows") {
        return {
          generation: "LR1",
          columns: ["name"],
          rows: [{ key: "k1", cells: { name: "Ada" } }],
          count: 1,
          count_complete: true,
          complete: true,
          next_after: null,
        };
      }
      if (route === "record") {
        recCalls += 1;
        if (failLiveRec) {
          throw Object.assign(new Error("busy"), {
            status: 503,
            payload: { code: "source_busy", error: "database is busy" },
          });
        }
        return {
          generation: "LR1",
          key: "k1",
          positional: false,
          label: "Ada",
          cells: { name: "Ada" },
          referenced_by: [],
        };
      }
      throw new Error(route);
    };
    const lrView = mount("lr.db/people", "record=k1");
    await ready(lrView);
    assert.equal(recCalls, 1);
    failLiveRec = true;
    onLiveRecChange?.({ path: "lr.db/people", generation: "LR2" });
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.equal(recCalls, 2);
    const lrPane = find(lrView.container, hasClass("table-record"));
    assert.match(text(lrPane), /Ada/, "transient live record error preserves rendered record");
    assert.match(
      text(find(lrPane, hasClass("table-record-live-notice"))),
      /busy/,
      "transient live record error shows warning notice",
    );
    lrView.handle.dispose();
    lrView.container.remove();

    // 2d. Columns menu quick filter (>12 fields) and checkbox sync on unchecking last column
    const manyFields = Array.from({ length: 15 }, (_, i) => ({
      name: `col_${i + 1}`,
      type: "text",
      filterable: true,
    }));
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return { generation: "M1", fields: manyFields };
      }
      return {
        generation: "M1",
        columns: manyFields.map((f) => f.name),
        rows: [
          {
            key: "@1",
            cells: Object.fromEntries(manyFields.map((f) => [f.name, "v"])),
          },
        ],
        count: 1,
        count_complete: true,
        complete: true,
        next_after: null,
      };
    };
    const colView = mount("wide15.csv", "cols=col_1", { live: "external" });
    await ready(colView);
    click(find(colView.container, hasClass("table-columns-button")));
    const cmenu = find(colView.container, hasClass("table-menu"));
    const cfilter = find(cmenu, hasClass("table-columns-filter"));
    assert.ok(cfilter, "Columns menu renders quick filter when fields.length > 12");
    cfilter.value = "col_15";
    dispatch(cfilter, "input");
    const visibleChecks = findAll(cmenu, hasClass("table-menu-check")).filter((l) => !l.hidden);
    assert.equal(visibleChecks.length, 1);
    cfilter.value = "";
    dispatch(cfilter, "input");
    const firstBox = findAll(
      cmenu,
      (n) => n.localName === "input" && n.dataset.field === "col_1",
    )[0];
    firstBox.checked = false;
    dispatch(firstBox, "change");
    await settle();
    const checkedAfterReset = findAll(
      cmenu,
      (n) => n.localName === "input" && n.dataset.field !== undefined && n.checked,
    );
    assert.equal(
      checkedAfterReset.length,
      15,
      "unchecking last column resets to defaults and syncs all checkboxes",
    );
    colView.handle.dispose();
    colView.container.remove();

    // 2e. Direct ?record= resolves before rows: Prev/Next appear once rows finish;
    // live inserts update Prev/Next targets & disabled state; body_markdown/diagnostics edits redraw;
    // in-record ref navigation clears pushedRecord; unpreviewed field hides Copy button.
    let releaseDirectRows = null;
    let liveRowsList = [
      { key: "k1", cells: { name: "Ada" } },
      { key: "k2", cells: { name: "Bob" } },
      { key: "k3", cells: { name: "Cy" } },
    ];
    let liveBody = "Original body";
    let onRecNavChange = null;
    sdk.watchFile = (_file, opts) => {
      onRecNavChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        onRecNavChange = null;
      };
    };
    sdk.fetchPluginData = async (_p, route, params) => {
      if (route === "schema") {
        return {
          generation: "RN1",
          fields: [
            { name: "name", type: "text", filterable: true },
            { name: "huge", type: "blob", filterable: false },
          ],
        };
      }
      if (route === "rows") {
        if (releaseDirectRows === null) {
          await new Promise((resolve) => {
            releaseDirectRows = resolve;
          });
        }
        return {
          generation: liveRowsList.length > 3 ? "RN2" : "RN1",
          columns: ["name", "huge"],
          rows: liveRowsList,
          count: liveRowsList.length,
          count_complete: true,
          complete: true,
          next_after: null,
        };
      }
      if (route === "record") {
        return {
          generation: liveRowsList.length > 3 ? "RN2" : "RN1",
          key: params.key,
          positional: false,
          label: params.key,
          cells: {
            name: liveRowsList.find((r) => r.key === params.key)?.cells.name ?? params.key,
            huge: { preview: false, length: 1048576 },
          },
          body_markdown: liveBody,
          field_diagnostics: { name: [liveBody] },
          referenced_by: [],
        };
      }
      throw new Error(route);
    };
    const directView = mount("recnav.db/people", "record=k2");
    await settle();
    const directPane = find(directView.container, hasClass("table-record"));
    assert.equal(directPane.hidden, false, "record renders before slow rows finish");
    assert.equal(
      findAll(directPane, hasClass("table-record-copy-field")).length,
      1,
      "unpreviewed blob field omits per-field Copy button",
    );
    releaseDirectRows();
    await ready(directView);
    assert.ok(
      find(directPane, hasClass("table-record-prev")),
      "Prev button syncs into open record once initial rows finish loading",
    );
    assert.ok(find(directPane, hasClass("table-record-next")));

    // Prepend k0 and update body_markdown while cells stay identical: live refresh must
    // redraw body_markdown and dynamically resolve Next from k2 -> k3 (not stale index).
    liveRowsList = [{ key: "k0", cells: { name: "Zero" } }, ...liveRowsList];
    liveBody = "Edited prose body";
    onRecNavChange?.({ path: "recnav.db/people", generation: "RN2" });
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.match(
      text(find(directPane, hasClass("table-record-body"))),
      /Edited prose body/,
      "live refresh redraws when body_markdown or field_diagnostics changes with identical cells",
    );
    click(find(directPane, hasClass("table-record-next")));
    await settle();
    assert.equal(
      directView.handle.state().record,
      "k3",
      "Next resolves live row index after prepend",
    );
    assert.ok(
      find(directPane, hasClass("table-record-next")).attributes.get("disabled"),
      "Next disables on last row",
    );
    directView.handle.dispose();
    directView.container.remove();

    // 2f. pushedRecord clears when in-record navigation changes the URL before Next,
    // so Back-to-table returns to the grid rather than history.back() to an earlier record.
    let historyBacks = 0;
    const origBack = history.back;
    history.back = () => {
      historyBacks += 1;
      origBack.call(history);
    };
    try {
      sdk.watchFile = () => () => {};
      sdk.fetchPluginData = async (_p, route, params) => {
        if (route === "schema") {
          return {
            generation: "NAV1",
            fields: [{ name: "name", type: "text", filterable: true }],
          };
        }
        if (route === "rows") {
          return {
            generation: "NAV1",
            columns: ["name"],
            rows: [
              { key: "k1", cells: { name: "A" } },
              { key: "k2", cells: { name: "B" } },
              { key: "k3", cells: { name: "C" } },
              { key: "k4", cells: { name: "D" } },
            ],
            count: 4,
            count_complete: true,
            complete: true,
            next_after: null,
          };
        }
        return {
          generation: "NAV1",
          key: params.key,
          positional: false,
          label: params.key,
          cells: { name: params.key },
          referenced_by: [],
        };
      };
      const prView = mount("prnav.db/people", "", { live: "external" });
      await ready(prView);
      // Open k1 from grid (pushes record=k1).
      click(rowsOf(prView)[0]);
      await settle();
      assert.equal(prView.handle.state().record, "k1");
      // Simulate in-record link navigating to k3 (pushes record=k3 while pushedRecord is k1).
      await sdk.navigation.open({ path: "prnav.db/people", query: "record=k3" });
      emit("popstate");
      await settle();
      assert.equal(prView.handle.state().record, "k3");
      const prPane = find(prView.container, hasClass("table-record"));
      click(find(prPane, hasClass("table-record-next")));
      await settle();
      assert.equal(prView.handle.state().record, "k4");
      // Clicking Back-to-table must replace to grid, NOT history.back() onto k1.
      const backsBefore = historyBacks;
      click(find(prPane, hasClass("table-back")));
      await settle();
      assert.equal(
        historyBacks,
        backsBefore,
        "Back-to-table must not history.back() to prior record",
      );
      assert.equal(prView.handle.state().record, null);
      prView.handle.dispose();
      prView.container.remove();
    } finally {
      history.back = origBack;
    }

    // 2g. Auto-scan zero-match exhaustion (count===0 && count_complete===true) fires 0 extra slices;
    // Pause during liveRefresh clears scan progress; suspend/resume during slice 16 finishes cleanly.
    let zeroSlices = 0;
    sdk.fetchPluginData = async (_p, route) => {
      if (route === "schema") {
        return { generation: "Z1", fields: [{ name: "txt", type: "text", filterable: true }] };
      }
      zeroSlices += 1;
      return {
        generation: "Z1",
        columns: ["txt"],
        rows: [],
        next_after: "c.futile",
        complete: false,
        truncated: false,
        reason: "budget",
        count: 0,
        count_complete: true,
        examined: 8192,
      };
    };
    const zeroView = mount("zero.db/notes", "q=none", { live: "external" });
    await ready(zeroView);
    tick(200);
    await settle();
    assert.equal(zeroSlices, 1, "count===0 && count_complete===true fires 0 auto-scan slices");
    assert.equal(find(zeroView.container, hasClass("table-stop-scan")), null);
    assert.equal(find(zeroView.container, hasClass("table-continue")), null);
    assert.match(text(zeroView.container), /No rows match\./);
    zeroView.handle.dispose();
    zeroView.container.remove();

    // Pause during liveRefresh while auto-scan is active must not leave progress bar stuck.
    let onPauseScanChange = null;
    let holdLiveFetch = false;
    let liveFetchCount = 0;
    sdk.watchFile = (_file, opts) => {
      onPauseScanChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        onPauseScanChange = null;
      };
    };
    sdk.fetchPluginData = async (_p, route, params, opts) => {
      if (route === "schema") {
        return { generation: "PS1", fields: [{ name: "txt", type: "text", filterable: true }] };
      }
      if (holdLiveFetch && !params.after) {
        liveFetchCount += 1;
        return await new Promise((_resolve, reject) => {
          opts?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
          );
        });
      }
      return {
        generation: "PS1",
        columns: ["txt"],
        rows: [],
        next_after: "c.next",
        complete: false,
        truncated: false,
        reason: "budget",
        count: 0,
        count_complete: false,
        examined: 8192,
      };
    };
    const pauseScanView = mount("pausescan.db/notes", "q=missing");
    await ready(pauseScanView);
    assert.ok(find(pauseScanView.container, hasClass("table-scan-progress")));
    holdLiveFetch = true;
    onPauseScanChange?.({ path: "pausescan.db/notes", generation: "PS2" });
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.equal(liveFetchCount, 1);
    click(find(pauseScanView.container, hasClass("table-live-pill")));
    await settle();
    assert.equal(
      find(pauseScanView.container, hasClass("table-scan-progress")),
      null,
      "Pause during liveRefresh clears scan progress bar",
    );
    assert.ok(
      find(pauseScanView.container, hasClass("table-continue")),
      "Pause during liveRefresh restores Continue search button",
    );
    pauseScanView.handle.dispose();
    pauseScanView.container.remove();

    // suspend/resume while the 16th auto-scan slice is in flight must retry slice 16 and clear progress.
    let sliceAttempt = 0;
    let slice16Pending = false;
    sdk.watchFile = () => () => {};
    sdk.fetchPluginData = async (_p, route, params, opts) => {
      if (route === "schema") {
        return { generation: "S16", fields: [{ name: "txt", type: "text", filterable: true }] };
      }
      if (!params.after) {
        return {
          generation: "S16",
          columns: ["txt"],
          rows: [],
          next_after: "c1",
          complete: false,
          truncated: false,
          reason: "budget",
          count: 0,
          count_complete: false,
          examined: 8192,
        };
      }
      sliceAttempt += 1;
      if (sliceAttempt === 16 && !slice16Pending) {
        slice16Pending = true;
        return await new Promise((_resolve, reject) => {
          opts?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
          );
        });
      }
      return {
        generation: "S16",
        columns: ["txt"],
        rows: [],
        next_after: `c${sliceAttempt + 1}`,
        complete: false,
        truncated: false,
        reason: "budget",
        count: 0,
        count_complete: false,
        examined: (sliceAttempt + 1) * 8192,
      };
    };
    const s16View = mount("s16.db/notes", "q=missing", { live: "external" });
    await ready(s16View);
    for (let i = 0; i < 16; i += 1) {
      tick(20);
      await settle();
    }
    assert.equal(sliceAttempt, 16, "reached in-flight 16th slice");
    s16View.handle.suspend();
    await settle();
    s16View.handle.resume();
    await settle();
    tick(20);
    await settle();
    assert.equal(sliceAttempt, 17, "aborted 16th slice was not charged against SEARCH_AUTO_SLICES");
    assert.equal(
      find(s16View.container, hasClass("table-scan-progress")),
      null,
      "scan progress clears once 16 completed slices finish",
    );
    assert.ok(find(s16View.container, hasClass("table-continue")));
    s16View.handle.dispose();
    s16View.container.remove();

    // 2h. columnWidths single-pass expansion computes rowLines against expanded widths.
    const expandedWidths = model.columnWidths(
      ["name"],
      [{ key: "@1", cells: { name: "123456789012345678" } }],
      [{ name: "name", type: "text" }],
      { name: 10 },
      { expandMargin: 4 },
    );
    assert.equal(expandedWidths.widths.name, 18);
    assert.equal(expandedWidths.lines, 1, "rowLines stays 1 when column expands to fit value");

    // 2i. Windowed scroll overlap retention, persistent spacers, cached theadHeight,
    // and clean full rebuild on sort / filter / empty / live-insert / dispose.
    let windowGen = "WR1";
    let windowRows = Array.from({ length: 650 }, (_, idx) => ({
      key: `@${idx + 1}`,
      cells: { n: idx + 1, label: `row-${idx + 1}` },
    }));
    let onWindowWatchChange = null;
    sdk.watchFile = (_file, opts) => {
      onWindowWatchChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        onWindowWatchChange = null;
      };
    };
    sdk.fetchPluginData = async (_p, route, params) => {
      if (route === "schema") {
        return {
          generation: windowGen,
          fields: [
            { name: "n", type: "integer", sortable: true, filterable: true, numeric: true },
            { name: "label", type: "text", sortable: true, filterable: true },
          ],
        };
      }
      let source = windowRows;
      if (params.q === "empty-query") {
        source = [];
      } else if (params.q === "subset") {
        source = windowRows.slice(0, 620);
      } else if (params.sort === "n" && params.order === "asc") {
        source = [...windowRows].sort((a, b) => a.cells.n - b.cells.n);
      } else if (params.sort === "n" && params.order === "desc") {
        source = [...windowRows].sort((a, b) => b.cells.n - a.cells.n);
      }
      const offset = params.after ? Number(params.after) : 0;
      const limit = Number(params.limit ?? 200);
      const slice = source.slice(offset, offset + limit);
      const next = offset + slice.length < source.length ? String(offset + slice.length) : null;
      return {
        generation: windowGen,
        columns: ["n", "label"],
        rows: slice,
        count: source.length,
        count_complete: true,
        complete: next === null,
        next_after: next,
      };
    };
    const wView = mount("window-retain.csv");
    wView.scroller.clientHeight = 352;
    const wThead = find(wView.container, (node) => node.localName === "thead");
    const wTbody = find(wView.container, (node) => node.localName === "tbody");
    let theadRectCalls = 0;
    wThead.getBoundingClientRect = () => {
      theadRectCalls += 1;
      return { top: 0, bottom: 32, left: 0, right: 800, width: 800, height: 32 };
    };
    await ready(wView);
    assert.equal(theadRectCalls, 1, "thead height is measured once on initial windowed draw");

    const snapshotWindow = () => {
      const children = [...wTbody.childNodes];
      assert.ok(children.length >= 3, "windowed tbody has beforeSpacer, rows, and afterSpacer");
      const firstSpacer = children[0];
      const lastSpacer = children.at(-1);
      assert.ok(firstSpacer.classes.has("table-spacer"), "first child is beforeSpacer");
      assert.ok(lastSpacer.classes.has("table-spacer"), "last child is afterSpacer");
      const byIndex = new Map();
      const rowNodes = children.slice(1, -1);
      for (let i = 0; i < rowNodes.length; i += 1) {
        const tr = rowNodes[i];
        assert.ok(!tr.classes.has("table-spacer"), "middle children are data rows");
        const idx = Number(tr.dataset.index);
        assert.equal(
          tr.attributes.get("aria-rowindex"),
          String(idx + 2),
          "aria-rowindex matches row index + 2",
        );
        if (i > 0) {
          assert.equal(idx, Number(rowNodes[i - 1].dataset.index) + 1, "rows stay in exact order");
        }
        byIndex.set(idx, tr);
      }
      return {
        beforeSpacer: firstSpacer,
        afterSpacer: lastSpacer,
        byIndex,
        start: Number(rowNodes[0].dataset.index),
        end: Number(rowNodes.at(-1).dataset.index) + 1,
      };
    };

    const snap0 = snapshotWindow();
    assert.equal(snap0.start, 0);
    // Focus and select rows 9..10 (inside the upcoming overlap [6, 22)) via keyboard.
    const firstRow0 = snap0.byIndex.get(0);
    assert.ok(firstRow0);
    firstRow0.focus();
    for (let stepIdx = 0; stepIdx < 9; stepIdx += 1) {
      key(documentStandIn.activeElement, "ArrowDown");
    }
    key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
    const focusedRowAfterKey = documentStandIn.activeElement;
    assert.equal(focusedRowAfterKey.dataset.index, "10", "keyboard focus stands on row 10");
    assert.equal(theadRectCalls, 1, "revealRow reuses cached theadHeight without layout read");

    // Incremental scroll DOWN past overscan (ROWS_OVERSCAN = 12): overlapping <tr> elements
    // and both spacers are retained (===), while exited top rows detach.
    wView.scroller.scrollTop = 18 * 32;
    dispatch(wView.scroller, "scroll");
    tick(16);
    const snap1 = snapshotWindow();
    assert.ok(snap1.start > snap0.start, "window shifted down");
    assert.ok(snap1.start < snap0.end, "window overlaps previous range");
    assert.equal(snap1.beforeSpacer, snap0.beforeSpacer, "beforeSpacer node reused in place");
    assert.equal(snap1.afterSpacer, snap0.afterSpacer, "afterSpacer node reused in place");
    assert.equal(
      snap1.beforeSpacer.firstChild.attributes.get("style"),
      `height: ${snap1.start * 32}px`,
      "beforeSpacer height updated in place",
    );
    const downOverlapStart = Math.max(snap0.start, snap1.start);
    const downOverlapEnd = Math.min(snap0.end, snap1.end);
    assert.ok(downOverlapEnd > downOverlapStart, "non-empty overlap on scroll down");
    for (let idx = downOverlapStart; idx < downOverlapEnd; idx += 1) {
      assert.equal(
        snap1.byIndex.get(idx),
        snap0.byIndex.get(idx),
        `overlapping row ${idx} retained same DOM node on scroll down`,
      );
    }
    for (let idx = snap0.start; idx < downOverlapStart; idx += 1) {
      assert.equal(
        snap0.byIndex.get(idx).parentNode,
        null,
        `exited row ${idx} detached from tbody`,
      );
    }
    assert.equal(
      documentStandIn.activeElement,
      focusedRowAfterKey,
      "focus stays on retained row node across overlap scroll",
    );
    assert.equal(
      snap1.byIndex.get(10)?.attributes.get("aria-selected"),
      "true",
      "aria-selected preserved on retained rows",
    );
    assert.equal(theadRectCalls, 1, "scroll down did not re-read thead.getBoundingClientRect()");

    // Incremental scroll UP: overlapping <tr> elements and both spacers are retained (===),
    // newly entered top rows prepend in exact order, and exited bottom rows detach.
    wView.scroller.scrollTop = 15 * 32;
    dispatch(wView.scroller, "scroll");
    tick(16);
    const snap2 = snapshotWindow();
    assert.ok(snap2.start < snap1.start, "window shifted up");
    assert.ok(snap2.end < snap1.end, "bottom of window shifted up");
    assert.equal(snap2.beforeSpacer, snap0.beforeSpacer, "beforeSpacer reused on scroll up");
    assert.equal(snap2.afterSpacer, snap0.afterSpacer, "afterSpacer reused on scroll up");
    const upOverlapStart = Math.max(snap1.start, snap2.start);
    const upOverlapEnd = Math.min(snap1.end, snap2.end);
    assert.ok(upOverlapEnd > upOverlapStart, "non-empty overlap on scroll up");
    for (let idx = upOverlapStart; idx < upOverlapEnd; idx += 1) {
      assert.equal(
        snap2.byIndex.get(idx),
        snap1.byIndex.get(idx),
        `overlapping row ${idx} retained same DOM node on scroll up`,
      );
    }
    for (let idx = upOverlapEnd; idx < snap1.end; idx += 1) {
      assert.equal(
        snap1.byIndex.get(idx).parentNode,
        null,
        `exited bottom row ${idx} detached from tbody`,
      );
    }
    assert.equal(theadRectCalls, 1, "scroll up did not re-read thead.getBoundingClientRect()");

    // Disjoint jump (no overlap) still reuses persistent spacers cleanly.
    wView.scroller.scrollTop = 120 * 32;
    dispatch(wView.scroller, "scroll");
    tick(16);
    const snapJump = snapshotWindow();
    assert.ok(snapJump.start >= snap2.end, "disjoint scroll jump");
    assert.equal(snapJump.beforeSpacer, snap0.beforeSpacer, "beforeSpacer reused on jump");
    assert.equal(snapJump.afterSpacer, snap0.afterSpacer, "afterSpacer reused on jump");
    assert.equal(
      documentStandIn.activeElement,
      wView.scroller,
      "focus moves to scroller when focused row exits window",
    );
    assert.equal(theadRectCalls, 1, "disjoint scroll jump still reuses cached theadHeight");

    // Sort triggers force full rebuild and invalidates cached theadHeight once.
    const callsBeforeSort = theadRectCalls;
    click(headerButton(wView, "n"));
    await settle();
    const snapSort = snapshotWindow();
    assert.equal(
      theadRectCalls,
      callsBeforeSort + 1,
      "header redraw invalidates theadHeight so it re-measures once",
    );
    for (const [idx, tr] of snapSort.byIndex) {
      const prev = snap2.byIndex.get(idx);
      if (prev) {
        assert.notEqual(tr, prev, `sort force-rebuilds row ${idx} cleanly`);
      }
    }

    // Filter to empty resets window state cleanly, then clearing filter rebuilds cleanly.
    const wSearch = find(wView.container, hasClass("table-search"));
    wSearch.value = "empty-query";
    dispatch(wSearch, "keydown", { key: "Enter" });
    await settle();
    assert.equal(wTbody.childNodes.length, 0, "empty table clears tbody and spacers");
    wSearch.value = "subset";
    dispatch(wSearch, "keydown", { key: "Enter" });
    await settle();
    const snapFilter = snapshotWindow();
    for (const [idx, tr] of snapFilter.byIndex) {
      assert.notEqual(tr, snapSort.byIndex.get(idx), `filter rebuilds row ${idx} cleanly`);
    }

    // Live insert rebuilds cleanly with no stale retained rows.
    windowGen = "WR2";
    windowRows = [{ key: "@0", cells: { n: 0, label: "inserted-top" } }, ...windowRows];
    onWindowWatchChange?.({ path: "window-retain.csv", generation: "WR2" });
    tick(LIVE_COALESCE * 2);
    await settle();
    const snapLive = snapshotWindow();
    assert.match(text(snapLive.byIndex.get(0)), /inserted-top/, "live insert renders new row");
    assert.notEqual(
      snapLive.byIndex.get(0),
      snapFilter.byIndex.get(0),
      "live insert force-rebuilds window cleanly",
    );

    wView.handle.dispose();
    wView.container.remove();

    // 2j. live: "external" exposes Pause pill, holds back refresh({ generation, live: true })
    // while paused and applies on Resume, renders list-of-ref chips with hover cards, passes
    // meta to renderJson, and mounts/disposes ctx.renderMarkdown.
    let extLiveGen = "EX1";
    let extLiveValue = "Initial";
    let extLiveRowsFetches = 0;
    let extSchemaFetches = 0;
    let jsonMetaSeen = null;
    let markdownMounted = 0;
    let markdownDisposed = 0;
    sdk.fetchPluginData = async (_p, route, params) => {
      if (route === "schema") {
        extSchemaFetches += 1;
        return {
          generation: extLiveGen,
          table: "terms",
          fields: [
            { name: "term_id", type: "text", key: true, filterable: true },
            { name: "title", type: "text", filterable: true },
            {
              name: "related_term_ids",
              type: "text",
              list: true,
              filterable: true,
              ref: { table: "terms", fields: ["related_term_ids"], to: ["term_id"] },
            },
            { name: "meta", type: "json", filterable: false },
          ],
        };
      }
      if (route === "rows") {
        extLiveRowsFetches += 1;
        return {
          generation: extLiveGen,
          columns: ["term_id", "title", "related_term_ids", "meta"],
          rows: [
            {
              key: "r.alpha",
              cells: {
                term_id: "alpha",
                title: extLiveValue,
                related_term_ids: [
                  { ref: { table: "terms", key: "r.beta", label: "Beta" } },
                  { ref: { table: "terms", key: null, label: "ghost", missing: true } },
                ],
                meta: { json: { tag: "core" }, preview: '{"tag":"core"}' },
              },
            },
          ],
          count: 1,
          count_complete: true,
          complete: true,
          next_after: null,
        };
      }
      if (route === "record") {
        return {
          generation: extLiveGen,
          key: params.key,
          positional: false,
          label: extLiveValue,
          source_path: "terms/alpha.md",
          body_markdown: "## Notes\n\nBody text.",
          cells: {
            term_id: "alpha",
            title: extLiveValue,
            related_term_ids: [
              { ref: { table: "terms", key: "r.beta", label: "Beta" } },
              { ref: { table: "terms", key: null, label: "ghost", missing: true } },
            ],
            meta: { json: { tag: "core" }, preview: '{"tag":"core"}' },
          },
          referenced_by: [],
        };
      }
      if (route === "card") {
        return { label: "Beta Term", cells: { term_id: "beta" } };
      }
      throw new Error(`unexpected ${route}`);
    };
    const extLiveView = mount("terms", "table=terms", {
      table: "terms",
      collectionRoot: "",
      live: "external",
      renderJson(_host, _val, meta) {
        jsonMetaSeen = meta;
        return { dispose() {} };
      },
      renderMarkdown(host, markdown, meta) {
        markdownMounted += 1;
        host.textContent = `[md:${meta?.record?.source_path}:${markdown}]`;
        return {
          dispose() {
            markdownDisposed += 1;
          },
        };
      },
    });
    await ready(extLiveView);
    const extPill = find(extLiveView.container, hasClass("table-live-pill"));
    assert.ok(extPill && !extPill.hidden, 'live: "external" shows the Live pill');
    assert.equal(text(extPill), "Live");

    // List-of-ref cell renders clickable .table-ref chip + hover card + missing badge in grid.
    const gridRefChip = find(extLiveView.container, hasClass("table-ref"));
    assert.ok(gridRefChip, "list-of-ref renders clickable .table-ref link");
    assert.equal(text(gridRefChip), "Beta");
    assert.equal(gridRefChip.dataset.refTable, "terms");
    assert.equal(gridRefChip.dataset.refKey, "r.beta");
    assert.ok(find(extLiveView.container, hasClass("table-stored-mark")), "missing ref marked");
    dispatch(gridRefChip, "pointerover");
    tick(1000);
    await settle();
    assert.match(tooltips.filter((t) => t.show).at(-1)?.show ?? "", /Beta Term/);

    // Pause holds back live: true external refreshes with zero fetches, then Resume applies latest.
    click(extPill);
    assert.equal(text(extPill), "Paused");
    const rowsBeforePause = extLiveRowsFetches;
    const schemasBeforePause = extSchemaFetches;
    extLiveGen = "EX2";
    extLiveValue = "Intermediate";
    await extLiveView.handle.refresh({ generation: "EX2", live: true });
    extLiveGen = "EX3";
    extLiveValue = "Final";
    await extLiveView.handle.refresh({ generation: "EX3", live: true });
    assert.equal(extLiveRowsFetches, rowsBeforePause, "paused external table skips row fetches");
    assert.equal(
      extSchemaFetches,
      schemasBeforePause,
      "paused external table skips schema fetches",
    );
    assert.equal(text(extPill), "Paused · 2 changes");

    // Resume triggers live refresh and applies EX3.
    click(extPill);
    assert.equal(text(extPill), "Live");
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.ok(extLiveRowsFetches > rowsBeforePause, "resume fetches held-back external update");
    assert.ok(extSchemaFetches > schemasBeforePause, "resume refreshes schema for new generation");
    assert.match(text(rowsOf(extLiveView)[0]), /Final/);

    // Open record: verifies list-of-ref in record, renderJson meta, and renderMarkdown mount+dispose.
    click(rowsOf(extLiveView)[0]);
    await settle();
    const extRecordPane = find(extLiveView.container, hasClass("table-record"));
    assert.equal(extRecordPane.hidden, false);
    assert.ok(
      find(extRecordPane, hasClass("table-ref")),
      "record inspector renders list-of-ref link",
    );
    assert.equal(jsonMetaSeen?.field?.name, "meta");
    assert.equal(jsonMetaSeen?.record?.source_path, "terms/alpha.md");
    assert.equal(markdownMounted, 1);
    assert.match(text(extRecordPane), /\[md:terms\/alpha\.md:## Notes/);
    click(find(extRecordPane, hasClass("table-back")));
    await settle();
    assert.equal(markdownDisposed, 1, "closing record disposes ctx.renderMarkdown handle");

    extLiveView.handle.dispose();
    extLiveView.container.remove();
  } finally {
    sdk.fetchPluginData = originalFetch;
    if (originalWatch) {
      sdk.watchFile = originalWatch;
    } else {
      delete sdk.watchFile;
    }
    pageWindow.navigator = originalClipboard;
  }
}

async function boundedRetentionAndRebasingInvariants() {
  // 1. Pure model invariants: MAX_RETAINED_ROWS, cursor anchors & compaction, front/back
  //    eviction with visible-row protection, upward merge/splice, baseIndex-aware joinPage
  //    and countText, and scroll-segment rebasing below and above SEGMENT_REBASE_PX.
  assert.equal(model.MAX_RETAINED_ROWS, 4000);
  assert.equal(model.MAX_CURSOR_ANCHORS, 512);
  assert.equal(model.SEGMENT_REBASE_PX, 8_000_000);

  // Cursor anchor recording, binary lookup, and bounded compaction
  let anchors = [{ index: 0, after: null }];
  for (let i = 1; i <= 600; i += 1) {
    anchors = model.recordAnchor(anchors, i * 1000, `c.${i * 1000}`, {
      protectStart: 596_000,
      protectEnd: 600_000,
    });
    assert.ok(
      anchors.length <= model.MAX_CURSOR_ANCHORS,
      `anchors stay <= MAX_CURSOR_ANCHORS (step ${i})`,
    );
  }
  assert.deepEqual(anchors[0], { index: 0, after: null }, "anchor 0 is always preserved");
  assert.equal(anchors.at(-1).index, 600_000, "furthest anchor is preserved");
  for (const idx of [596_000, 597_000, 598_000, 599_000, 600_000]) {
    assert.equal(
      model.nearestAnchor(anchors, idx).index,
      idx,
      `protected retained boundary ${idx} kept intact during compaction`,
    );
  }
  for (let i = 1; i < anchors.length; i += 1) {
    assert.ok(anchors[i].index > anchors[i - 1].index, "anchors stay strictly sorted");
  }
  const nearMid = model.nearestAnchor(anchors, 250_500);
  assert.ok(nearMid.index <= 250_500 && nearMid.index > 0, "nearestAnchor finds <= target");

  // Front eviction aligns to anchor boundaries and never exceeds maxRows
  const makeRow = (n) => ({ key: `@${n}`, cells: { n, label: `row-${n}` } });
  const fivePages = Array.from({ length: 5000 }, (_, i) => makeRow(i + 1));
  const fiveAnchors = [
    { index: 0, after: null },
    { index: 1000, after: "off:1000" },
    { index: 2000, after: "off:2000" },
    { index: 3000, after: "off:3000" },
    { index: 4000, after: "off:4000" },
    { index: 5000, after: "off:5000" },
  ];
  const frontTrimmed = model.trimRetainedWindow(
    {
      baseIndex: 0,
      rows: fivePages,
      anchors: fiveAnchors,
      next_after: "off:5000",
      complete: false,
    },
    { maxRows: 4000, prefer: "front", protectStart: 4800, protectEnd: 4850 },
  );
  assert.equal(frontTrimmed.baseIndex, 1000);
  assert.equal(frontTrimmed.rows.length, 4000);
  assert.equal(frontTrimmed.rows[0].key, "@1001");
  assert.equal(frontTrimmed.next_after, "off:5000");

  // Protected visible viewport near the front forces back-trim fallback instead of evicting visible rows
  const protectFront = model.trimRetainedWindow(
    {
      baseIndex: 0,
      rows: fivePages,
      anchors: fiveAnchors,
      next_after: "off:5000",
      complete: false,
    },
    { maxRows: 4000, prefer: "front", protectStart: 20, protectEnd: 60 },
  );
  assert.equal(protectFront.baseIndex, 0, "visible rows at front are never evicted");
  assert.equal(protectFront.rows.length, 4000);
  assert.equal(protectFront.next_after, "off:4000", "back-trim sets exact anchor next_after");
  assert.equal(protectFront.complete, false);

  // mergeEarlierWindow prepends [0..1000) onto [1000..5000) and trims tail at anchor 4000
  const mergedUp = model.mergeEarlierWindow(
    {
      baseIndex: 1000,
      rows: fivePages.slice(1000),
      anchors: fiveAnchors,
      next_after: "off:5000",
      complete: false,
    },
    {
      baseIndex: 0,
      rows: fivePages.slice(0, 1000),
      next_after: "off:1000",
      complete: false,
    },
    { maxRows: 4000, protectStart: 950, protectEnd: 1020 },
  );
  assert.equal(mergedUp.baseIndex, 0);
  assert.equal(mergedUp.rows.length, 4000);
  assert.equal(mergedUp.rows[0].key, "@1");
  assert.equal(mergedUp.rows[3999].key, "@4000");
  assert.equal(mergedUp.next_after, "off:4000");
  assert.equal(mergedUp.complete, false);

  // joinPage and countText account for baseIndex > 0
  const joinedTail = model.joinPage(
    {
      baseIndex: 6000,
      rows: [makeRow(6001), makeRow(6002)],
      columns: ["n", "label"],
      next_after: "off:6002",
      complete: false,
      truncated: false,
      count: 2000,
      count_complete: false,
      generation: "B1",
    },
    {
      rows: [makeRow(6003)],
      columns: ["n", "label"],
      next_after: null,
      complete: true,
      truncated: false,
      count: null,
      count_complete: false,
      generation: "B1",
    },
  );
  assert.equal(joinedTail.count, 6003, "joinPage uses baseIndex + rows.length on final page");
  assert.equal(joinedTail.count_complete, true);
  assert.equal(
    model.countText(
      {
        baseIndex: 6000,
        rows: Array.from({ length: 4000 }, (_, i) => makeRow(6001 + i)),
        columns: ["n"],
        next_after: "off:10000",
        complete: false,
        truncated: false,
        count: 2000,
        count_complete: false,
      },
      false,
    ),
    "At least 10,000 rows",
  );
  assert.equal(
    model.countText(
      {
        baseIndex: 6000,
        rows: Array.from({ length: 4000 }, (_, i) => makeRow(6001 + i)),
        columns: ["n"],
        next_after: "off:10000",
        complete: false,
        truncated: false,
        count: null,
        count_complete: false,
      },
      false,
    ),
    "10,000+ rows",
  );

  // Scroll-segment rebasing keeps physical tbody height <= rebasePx while preserving logical top
  const rebasedFwd = model.resolveScrollWindow({
    scrollTop: 85 * 32 + 7,
    viewport: 320,
    rowHeight: 32,
    overscan: 4,
    total: 1000,
    baseIndex: 50,
    retainedCount: 200,
    segmentStart: 0,
    rebasePx: 3200, // 100 rows per physical segment
  });
  assert.equal(rebasedFwd.rebased, true, "crossing 75% forward rebases segmentStart");
  assert.ok(rebasedFwd.segmentStart > 0);
  const physicalHeightFwd =
    rebasedFwd.beforeSpacerPx +
    (rebasedFwd.drawnEnd - rebasedFwd.drawnStart) * 32 +
    rebasedFwd.afterSpacerPx;
  assert.equal(physicalHeightFwd, 3200, "physical tbody height stays capped at rebasePx");
  assert.equal(
    rebasedFwd.segmentStart + Math.floor(rebasedFwd.scrollTop / 32),
    85,
    "logical row at viewport top stays exact after forward rebase",
  );
  assert.equal(
    rebasedFwd.scrollTop % 32,
    7,
    "intra-row pixel offset stays exact after forward rebase",
  );
  const rebasedBack = model.resolveScrollWindow({
    scrollTop: 10 * 32 + 5,
    viewport: 320,
    rowHeight: 32,
    overscan: 4,
    total: 1000,
    baseIndex: 0,
    retainedCount: 200,
    segmentStart: 200,
    rebasePx: 3200,
  });
  assert.equal(rebasedBack.rebased, true, "crossing 25% backward rebases segmentStart");
  assert.ok(rebasedBack.segmentStart < 200);
  assert.equal(
    rebasedBack.segmentStart + Math.floor(rebasedBack.scrollTop / 32),
    210,
    "logical row at viewport top stays exact after backward rebase",
  );
  assert.equal(
    rebasedBack.scrollTop % 32,
    5,
    "intra-row pixel offset stays exact after back rebase",
  );

  // Disjoint viewport outside retained range produces non-negative full-height spacers
  const midFlightLayout = model.resolveScrollWindow({
    scrollTop: 500 * 32,
    viewport: 320,
    rowHeight: 32,
    overscan: 12,
    total: 10_000,
    baseIndex: 6000,
    retainedCount: 4000,
    segmentStart: 0,
    rebasePx: 8_000_000,
  });
  assert.equal(midFlightLayout.drawnStart, midFlightLayout.drawnEnd);
  assert.equal(
    midFlightLayout.beforeSpacerPx + midFlightLayout.afterSpacerPx,
    10_000 * 32,
    "mid-flight spacers preserve total scroll height without collapsing scrollTop",
  );

  // 2. End-to-end mountTable DOM invariants across a 12,000-row table (> MAX_RETAINED_ROWS):
  //    forward paging + monotonic front eviction, continuous beforeSpacer/scrollTop, upward
  //    anchor reload + back trimming, forward resumption with zero duplicates/skips, far
  //    jump (Home), selection + TSV copy & record Prev/Next at baseIndex > 0, honest Print,
  //    liveRefresh at baseIndex > 0, generation expiry on upward reload, and dispose abort.
  const originalFetch = sdk.fetchPluginData;
  const originalWatch = sdk.watchFile;
  const originalClipboard = pageWindow.navigator;
  let copiedPayloads = [];
  pageWindow.navigator = {
    clipboard: {
      writeText: async (value) => {
        copiedPayloads.push(value);
      },
    },
  };

  try {
    let totalRows = 12_000;
    let gen = "BIG1";
    let prependCount = 0;
    let countComplete = false;
    let rowRequests = [];
    let onBigChange = null;
    let holdRowFetch = null;

    const bigRowAt = (logicalOffset) => {
      if (logicalOffset < prependCount) {
        const id = prependCount - logicalOffset;
        return { key: `new-${id}`, cells: { n: -id, label: `prepended-${id}` } };
      }
      const n = logicalOffset - prependCount + 1;
      return { key: `@${n}`, cells: { n, label: `row-${n}` } };
    };

    sdk.watchFile = (_file, opts) => {
      onBigChange = opts.onChange;
      void Promise.resolve().then(() => opts.onState?.("live", null));
      return () => {
        onBigChange = null;
      };
    };
    sdk.fetchPluginData = async (_plugin, route, params, opts) => {
      if (route === "schema") {
        return {
          generation: gen,
          fields: [
            { name: "n", type: "integer", sortable: true, filterable: true, numeric: true },
            { name: "label", type: "text", sortable: true, filterable: true },
          ],
        };
      }
      if (route === "record") {
        const pos = model.rowPosition(params.key);
        const n = pos ?? 1;
        return {
          generation: gen,
          key: params.key,
          positional: pos !== null,
          label: `Row ${n}`,
          cells: { n, label: `row-${n}` },
          referenced_by: [],
        };
      }
      if (route === "rows") {
        rowRequests.push({ after: params.after ?? null, limit: Number(params.limit) });
        if (holdRowFetch) {
          await new Promise((resolve, reject) => {
            opts?.signal?.addEventListener("abort", () =>
              reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
            );
            holdRowFetch.push(resolve);
          });
        }
        let offset = 0;
        if (params.after) {
          assert.match(params.after, /^off:\d+$/, `valid server cursor token: ${params.after}`);
          offset = Number(params.after.slice(4));
        }
        const limit = Number(params.limit ?? 200);
        const end = Math.min(totalRows, offset + limit);
        const slice = [];
        for (let i = offset; i < end; i += 1) {
          slice.push(bigRowAt(i));
        }
        const nextAfter = end < totalRows ? `off:${end}` : null;
        return {
          generation: gen,
          columns: ["n", "label"],
          rows: slice,
          count: countComplete ? totalRows : Math.min(totalRows, 2000),
          count_complete: countComplete,
          complete: nextAfter === null,
          truncated: false,
          next_after: nextAfter,
        };
      }
      throw new Error(`unexpected route ${route}`);
    };

    const bigView = mount("big-12k.csv");
    bigView.scroller.clientHeight = 352;
    const bigTbody = find(bigView.container, (node) => node.localName === "tbody");

    /** Read the full currently retained slice via the public Copy-as-JSON export menu. */
    const readRetainedSlice = async () => {
      copiedPayloads = [];
      const btn = find(bigView.container, hasClass("table-export-button"));
      click(btn);
      const menu = find(bigView.container, hasClass("table-menu"));
      const jsonItem = findAll(menu, hasClass("menu-item")).find((item) =>
        text(item).includes("JSON"),
      );
      click(jsonItem);
      await settle();
      return JSON.parse(copiedPayloads[0]);
    };

    const scrollBigTo = async (rowIndex) => {
      dispatch(bigView.scroller, "wheel");
      bigView.scroller.scrollTop = rowIndex * 32;
      dispatch(bigView.scroller, "scroll");
      tick(16);
      await settle();
      tick(16);
      await settle();
    };

    const inspectSpacersAndOrder = () => {
      const children = [...bigTbody.childNodes];
      const before = children[0];
      const after = children.at(-1);
      assert.ok(before.classes.has("table-spacer"), "first child is beforeSpacer");
      assert.ok(after.classes.has("table-spacer"), "last child is afterSpacer");
      const dataRows = children.slice(1, -1);
      assert.ok(dataRows.length > 0, "visible rows mounted with no blank trap");
      const firstIdx = Number(dataRows[0].dataset.index);
      assert.equal(
        before.firstChild.attributes.get("style"),
        `height: ${firstIdx * 32}px`,
        `beforeSpacer matches logical start (${firstIdx} * 32)`,
      );
      for (let i = 0; i < dataRows.length; i += 1) {
        const idx = Number(dataRows[i].dataset.index);
        assert.equal(idx, firstIdx + i, "mounted rows are strictly contiguous");
        assert.equal(
          dataRows[i].attributes.get("aria-rowindex"),
          String(idx + 2),
          "aria-rowindex equals logical index + 2",
        );
      }
      return { firstIdx, lastIdx: Number(dataRows.at(-1).dataset.index), dataRows };
    };

    await ready(bigView);
    let prevBase = 0;
    // Scroll monotonically down through 12,000 rows in 900-row steps.
    for (let target = 150; target <= 11_950; target += 900) {
      const expectedTop = target * 32;
      await scrollBigTo(target);
      assert.equal(
        bigView.scroller.scrollTop,
        expectedTop,
        `scrollTop stayed stationary during paging/eviction at row ${target}`,
      );
      const retained = await readRetainedSlice();
      assert.ok(
        retained.length <= model.MAX_RETAINED_ROWS,
        `retained rows (${retained.length}) stayed <= MAX_RETAINED_ROWS at row ${target}`,
      );
      const curBase = retained[0].n - 1;
      assert.ok(
        curBase >= prevBase,
        `baseIndex advanced monotonically (${prevBase} -> ${curBase}) at row ${target}`,
      );
      prevBase = curBase;
      // Contiguous with zero skips or duplicates inside retained slice
      for (let i = 1; i < retained.length; i += 1) {
        assert.equal(retained[i].n, retained[i - 1].n + 1, "no duplicate or skipped rows retained");
      }
      inspectSpacersAndOrder();
    }
    assert.ok(prevBase >= 8000, `front eviction advanced baseIndex deep into table (${prevBase})`);
    assert.equal(
      text(find(bigView.container, hasClass("table-status"))),
      "12,000 rows",
      "final page reports exact 12,000 total count even while retaining <= 4,000 rows",
    );

    // Selection + TSV copy + Record open & Next while baseIndex > 0
    const deepDrawn = inspectSpacersAndOrder();
    const selStartIdx = deepDrawn.firstIdx + 2;
    const selRow = deepDrawn.dataRows[2];
    selRow.focus();
    dispatch(selRow, "focusin");
    key(selRow, "ArrowDown", { shiftKey: true });
    key(documentStandIn.activeElement, "ArrowDown", { shiftKey: true });
    let deepCopied = null;
    dispatch(bigView.container.firstChild, "copy", {
      clipboardData: {
        setData: (_type, value) => {
          deepCopied = value;
        },
      },
    });
    assert.equal(
      deepCopied,
      `n\tlabel\n${selStartIdx + 1}\trow-${selStartIdx + 1}\n${selStartIdx + 2}\trow-${selStartIdx + 2}\n${selStartIdx + 3}\trow-${selStartIdx + 3}\n`,
      "Shift+Down TSV copy slices exact logical rows when baseIndex > 0",
    );
    key(documentStandIn.activeElement, "Escape");
    key(documentStandIn.activeElement, "Enter");
    await settle();
    const deepRecPane = find(bigView.container, hasClass("table-record"));
    assert.equal(
      text(find(deepRecPane, hasClass("table-record-title"))),
      `Row ${selStartIdx + 3}`,
      "Enter opens exact logical record when baseIndex > 0",
    );
    click(find(deepRecPane, hasClass("table-record-next")));
    await settle();
    assert.equal(
      text(find(deepRecPane, hasClass("table-record-title"))),
      `Row ${selStartIdx + 4}`,
      "Record Next steps to next logical row when baseIndex > 0",
    );
    click(find(deepRecPane, hasClass("table-back")));
    await settle();

    // Print while baseIndex > 0 announces exact retained range honestly
    const retainedBeforePrint = await readRetainedSlice();
    const firstRetainedNum = retainedBeforePrint[0].n;
    emit("beforeprint");
    const printNoteText = text(find(bigView.container, hasClass("table-print-note")));
    assert.equal(rowsOf(bigView).length, 2000, "print draws PRINT_MAX_ROWS of retained slice");
    assert.equal(
      printNoteText,
      `Rows ${model.formatCount(firstRetainedNum)} to ${model.formatCount(firstRetainedNum + 1999)} of 12,000. A printout holds at most 2,000 rows; search or filter for the ones to print.`,
      "print note names the exact retained slice range when baseIndex > 0",
    );
    emit("afterprint");

    // Scroll back UP near baseIndex: reloads earlier segment via saved cursor anchor, trims tail
    rowRequests = [];
    const baseBeforeUp = firstRetainedNum - 1;
    const upTarget = baseBeforeUp + 30;
    await scrollBigTo(upTarget);
    assert.equal(
      bigView.scroller.scrollTop,
      upTarget * 32,
      "scrollTop does not jump on upward reload",
    );
    assert.ok(
      rowRequests.some((req) => req.after === `off:${baseBeforeUp - 1000}`),
      `upward reload fetched from saved anchor off:${baseBeforeUp - 1000} (got ${JSON.stringify(rowRequests)})`,
    );
    const retainedAfterUp = await readRetainedSlice();
    assert.ok(
      retainedAfterUp.length <= model.MAX_RETAINED_ROWS,
      "upward reload keeps rows.length <= MAX_RETAINED_ROWS via tail eviction",
    );
    assert.equal(
      retainedAfterUp[0].n,
      baseBeforeUp - 999,
      "baseIndex moved back cleanly by 1 page",
    );
    for (let i = 1; i < retainedAfterUp.length; i += 1) {
      assert.equal(
        retainedAfterUp[i].n,
        retainedAfterUp[i - 1].n + 1,
        "no duplicate/skipped rows after upward reload",
      );
    }
    const trimmedTailEnd = retainedAfterUp.at(-1).n;
    assert.ok(trimmedTailEnd < 12_000, "trailing rows evicted to stay within MAX_RETAINED_ROWS");
    inspectSpacersAndOrder();

    // Re-scroll back DOWN past trimmedTailEnd: resumes from exact saved next_after with zero duplicates/skips
    rowRequests = [];
    await scrollBigTo(trimmedTailEnd - 30);
    assert.ok(
      rowRequests.some((req) => req.after === `off:${trimmedTailEnd}`),
      `downward resumption used exact cursor off:${trimmedTailEnd} (got ${JSON.stringify(rowRequests)})`,
    );
    const retainedAfterResume = await readRetainedSlice();
    assert.ok(retainedAfterResume.length <= model.MAX_RETAINED_ROWS);
    assert.equal(retainedAfterResume.at(-1).n, 12_000, "resumed cleanly to final row 12,000");
    for (let i = 1; i < retainedAfterResume.length; i += 1) {
      assert.equal(
        retainedAfterResume[i].n,
        retainedAfterResume[i - 1].n + 1,
        "zero duplicates or skips on downward resumption",
      );
    }

    // Far upward jump straight to row 500 uses saved anchor in 1 fetch (no walk across 8 pages)
    rowRequests = [];
    await scrollBigTo(500);
    assert.equal(rowRequests.length, 1, "far upward jump reloads from nearest anchor in 1 request");
    assert.equal(rowRequests[0].after, "off:200");
    const jumpedDrawn = inspectSpacersAndOrder();
    assert.ok(
      jumpedDrawn.firstIdx <= 500 && jumpedDrawn.lastIdx >= 500,
      "row 500 rendered immediately after far jump",
    );

    // Print when baseIndex > 0 and retained slice <= PRINT_MAX_ROWS (1,000 rows retained at [200, 1200))
    emit("beforeprint");
    assert.equal(
      text(find(bigView.container, hasClass("table-print-note"))),
      "Rows 201 to 1,200 of 12,000. Only the rows currently retained in memory are printed; search or filter for others.",
      "print note still announces slice when baseIndex > 0 and rows.length <= PRINT_MAX_ROWS",
    );
    emit("afterprint");

    // Live refresh while scrolled deep (baseIndex > 0): refreshes active segment with scroll anchoring
    countComplete = true;
    for (const target of [1100, 2100, 3100, 4100, 5100, 5500]) {
      await scrollBigTo(target);
    }
    const beforeLiveRetained = await readRetainedSlice();
    assert.ok(beforeLiveRetained[0].n > 1, "baseIndex > 0 before deep liveRefresh");
    const topBeforeLive = bigView.scroller.scrollTop;
    prependCount = 2;
    totalRows = 12_002;
    gen = "BIG2";
    onBigChange?.({ path: "big-12k.csv", generation: "BIG2" });
    tick(LIVE_COALESCE * 2);
    await settle();
    assert.equal(
      bigView.scroller.scrollTop,
      topBeforeLive + 2 * 32,
      "liveRefresh at baseIndex > 0 compensates scrollTop by +2 rows to keep anchor stationary",
    );
    const afterLiveRetained = await readRetainedSlice();
    assert.ok(
      afterLiveRetained.length <= model.MAX_RETAINED_ROWS,
      "liveRefresh keeps retained rows <= MAX_RETAINED_ROWS",
    );

    // Generation mismatch during upward anchor reload surfaces cursor_expired without splicing
    const baseBeforeExpire = afterLiveRetained[0].n - 1 + prependCount;
    rowRequests = [];
    gen = "BIG3";
    await scrollBigTo(baseBeforeExpire + 20);
    assert.equal(
      rowRequests.length,
      1,
      "generation mismatch on upward reload stops immediately without retrying in a loop",
    );
    assert.ok(
      shown(bigView).notes.some((note) => note.includes("changed while it was being read")),
      "generation mismatch on upward anchor reload reports cursor_expired cleanly",
    );

    bigView.handle.dispose();
    bigView.container.remove();

    // Dispose cancels an in-flight upward anchor reload cleanly without mutating or throwing
    prependCount = 0;
    totalRows = 6000;
    gen = "CANCEL1";
    const cancelView = mount("cancel-6k.csv");
    cancelView.scroller.clientHeight = 352;
    await ready(cancelView);
    for (const target of [150, 1100, 2100, 3100, 4100, 5100]) {
      await scrollBigToTarget(cancelView, target);
    }
    holdRowFetch = [];
    cancelView.scroller.scrollTop = 1230 * 32;
    dispatch(cancelView.scroller, "scroll");
    tick(16);
    await settle();
    assert.equal(holdRowFetch.length, 1, "upward anchor reload is in flight");
    cancelView.handle.dispose();
    const pendingResolvers = holdRowFetch.splice(0);
    holdRowFetch = null;
    for (const release of pendingResolvers) {
      release();
    }
    await settle();
    cancelView.container.remove();

    // ── Round-1 review regressions (C8, D4, A4, A7, B5, C3, C4, C6, C7, D3) ──

    // C8.1: compactAnchors drops lone unpinned anchor instead of dropping a pinned anchor.
    const loneUnpinned = model.recordAnchor(
      [
        { index: 0, after: null },
        { index: 1000, after: "c1000" },
        { index: 2000, after: "c2000" },
        { index: 3000, after: "c3000" },
        { index: 4000, after: "c4000" },
      ],
      5000,
      "c5000",
      { maxAnchors: 5, protectStart: 2000, protectEnd: 5000 },
    );
    assert.deepEqual(
      loneUnpinned.map((a) => a.index),
      [0, 2000, 3000, 4000, 5000],
      "compactAnchors drops lone unpinned anchor and keeps all pinned anchors (C8.1)",
    );

    // D4.1: Short byte-capped pages (5 rows/page) do not trap 400–510 anchors in retained window.
    let shortAnchors = [{ index: 0, after: null }];
    for (let idx = 5; idx <= 20_000; idx += 5) {
      shortAnchors = model.recordAnchor(shortAnchors, idx, `off:${idx}`, {
        maxAnchors: model.MAX_CURSOR_ANCHORS,
        protectStart: Math.max(0, idx - model.MAX_RETAINED_ROWS),
        protectEnd: idx,
      });
    }
    const anchorsInRetained = shortAnchors.filter((a) => a.index >= 16_000 && a.index <= 20_000);
    assert.ok(
      anchorsInRetained.length <= 160,
      `short-page compaction caps retained anchors (${anchorsInRetained.length} <= 160) to preserve history (D4.1)`,
    );
    let maxHistoricalGap = 0;
    for (let i = 1; i < shortAnchors.length; i += 1) {
      maxHistoricalGap = Math.max(
        maxHistoricalGap,
        shortAnchors[i].index - shortAnchors[i - 1].index,
      );
    }
    assert.ok(
      maxHistoricalGap <= 150,
      `historical anchor gap stays tightly bounded (${maxHistoricalGap} <= 150) under 5-row pages (D4.1)`,
    );

    // C8.2: resolveScrollWindow sets rebased=true and preserves logical offset on segment collapse.
    const collapsed = model.resolveScrollWindow({
      scrollTop: 50 * 32,
      viewport: 352,
      rowHeight: 32,
      overscan: 12,
      total: 2000,
      baseIndex: 0,
      retainedCount: 2000,
      segmentStart: 1000,
      rebasePx: 5000 * 32,
    });
    assert.equal(collapsed.segmentStart, 0, "segment collapses to 0 when total <= capacity");
    assert.equal(collapsed.rebased, true, "segment collapse signals rebased=true (C8.2)");
    assert.equal(
      collapsed.scrollTop,
      1050 * 32,
      "segment collapse preserves logical row 1050 (C8.2)",
    );

    // C8.3: mergeEarlierWindow preserves tail rows and complete flag on interior-subset fetch.
    const interiorHeld = {
      baseIndex: 1000,
      rows: Array.from({ length: 4000 }, (_, i) => makeRow(1001 + i)),
      anchors: [
        { index: 0, after: null },
        { index: 1000, after: "off:1000" },
        { index: 2000, after: "off:2000" },
        { index: 3000, after: "off:3000" },
        { index: 4000, after: "off:4000" },
      ],
      next_after: null,
      complete: true,
    };
    const interiorMerged = model.mergeEarlierWindow(
      interiorHeld,
      {
        baseIndex: 2000,
        rows: Array.from({ length: 1000 }, (_, i) => makeRow(2001 + i)),
        next_after: "off:3000",
        complete: false,
      },
      { maxRows: 4000 },
    );
    assert.equal(interiorMerged.baseIndex, 1000, "interior merge keeps baseIndex 1000 (C8.3)");
    assert.equal(
      interiorMerged.rows.length,
      4000,
      "interior merge preserves tail rows [3000..5000) (C8.3)",
    );
    assert.equal(interiorMerged.complete, true, "interior merge preserves complete=true (C8.3)");
    assert.equal(
      interiorMerged.next_after,
      null,
      "interior merge preserves next_after=null (C8.3)",
    );

    // A4 + D3: Scrolling back down while an earlier prefetch is in flight does NOT wedge paging,
    // and overlapping readMore/readSegment prefetches preserve mounted <tr> DOM identity.
    prependCount = 0;
    totalRows = 10_000;
    countComplete = true;
    gen = "A4D3";
    const scrollView = mount("a4-d3-10k.csv");
    scrollView.scroller.clientHeight = 352;
    await ready(scrollView);
    // Check D3 on readMore(): mounted <tr> identity is preserved when reading ahead!
    await scrollBigToTarget(scrollView, 150);
    const tbodyScroll = find(scrollView.container, (el) => el.localName === "tbody");
    const mountedBeforeMore = [...tbodyScroll.childNodes].filter(
      (tr) => tr.dataset?.index !== undefined,
    );
    const sampleBeforeMore = mountedBeforeMore[Math.floor(mountedBeforeMore.length / 2)];
    const sampleIndexMore = sampleBeforeMore.dataset.index;
    // Scroll slightly past read-ahead to trigger readMore without changing middle row visibility.
    await scrollBigToTarget(scrollView, 151);
    const sampleAfterMore = [...tbodyScroll.childNodes].find(
      (tr) => tr.dataset?.index === sampleIndexMore,
    );
    assert.equal(
      sampleAfterMore,
      sampleBeforeMore,
      "readMore prefetch preserves existing mounted <tr> DOM nodes in place (D3)",
    );

    // Advance deep to baseIndex >= 6000
    for (const target of [1100, 2100, 3100, 4100, 5100, 6100, 7100, 8100, 9100, 9600]) {
      await scrollBigToTarget(scrollView, target);
    }
    // Check A4: Start upward prefetch near baseIndex, scroll back down to 9600 while in flight,
    // release fetch -> mergeEarlierWindow trims fetched segment for viewport protection,
    // and subsequent upward reload MUST still work (moreFailed stays false!).
    holdRowFetch = [];
    scrollView.scroller.scrollTop = 6050 * 32;
    dispatch(scrollView.scroller, "scroll");
    tick(16);
    await settle();
    assert.ok(holdRowFetch.length >= 1, "upward prefetch is in flight (A4)");
    // Scroll back down to 9600 before fetch completes
    scrollView.scroller.scrollTop = 9600 * 32;
    dispatch(scrollView.scroller, "scroll");
    tick(16);
    await settle();
    const a4Resolvers = holdRowFetch.splice(0);
    holdRowFetch = null;
    for (const release of a4Resolvers) {
      release();
    }
    await settle();
    // Now actually scroll back up to 500: paging must NOT be wedged!
    rowRequests = [];
    await scrollBigToTarget(scrollView, 500);
    assert.ok(
      rowRequests.length >= 1,
      `paging remains active after viewport-protected earlier prefetch (A4, reqs=${rowRequests.length})`,
    );

    // A7: Pressing Home from a deep focused row (baseIndex > 0) restores keyboard focus to row 0
    // after readSegment loads [0, ...).
    for (const target of [1100, 2100, 3100, 4100, 5100, 6100, 7100, 8100, 9100]) {
      await scrollBigToTarget(scrollView, target);
    }
    const deepTr = [...tbodyScroll.childNodes].find((tr) => tr.dataset?.index !== undefined);
    assert.ok(deepTr, "a deep row is mounted before Home key");
    deepTr.focus();
    dispatch(deepTr, "focusin");
    key(deepTr, "Home");
    // Simulate real browser behavior where detaching the focused <tr> resets activeElement to body.
    if (!scrollView.scroller.contains(documentStandIn.activeElement)) {
      documentStandIn.activeElement = documentStandIn.body;
    }
    tick(16);
    await settle();
    tick(16);
    await settle();
    const row0Tr = [...tbodyScroll.childNodes].find((tr) => tr.dataset?.index === "0");
    assert.ok(row0Tr, "row 0 mounted after Home key from evicted range (A7)");
    assert.equal(
      documentStandIn.activeElement,
      row0Tr,
      "Home key into evicted range restores keyboard focus onto row 0 after readSegment (A7)",
    );

    // C3: liveRefresh() while scrolled into an evicted range preserves viewport position (~500)
    // instead of snapping back to baseIndex (6200).
    for (const target of [1100, 2100, 3100, 4100, 5100, 6100, 7100, 8100, 9100]) {
      await scrollBigToTarget(scrollView, target);
    }
    holdRowFetch = [];
    scrollView.scroller.scrollTop = 500 * 32;
    dispatch(scrollView.scroller, "scroll");
    tick(16);
    await settle();
    // Release holdRowFetch ONLY after liveRefresh triggers (or let liveRefresh abort it!).
    const staleJumpResolvers = holdRowFetch.splice(0);
    holdRowFetch = null;
    rowRequests = [];
    gen = "A4D3_LIVE";
    onBigChange?.({ path: "a4-d3-10k.csv", generation: "A4D3_LIVE" });
    tick(LIVE_COALESCE * 2);
    for (const release of staleJumpResolvers) {
      release();
    }
    await settle();
    assert.equal(
      Math.floor(scrollView.scroller.scrollTop / 32),
      500,
      "liveRefresh while scrolled into evicted range stays at row 500 instead of snapping to baseIndex (C3)",
    );
    assert.ok(
      rowRequests.length <= 3,
      `liveRefresh at row 500 walks only to row 500 (${rowRequests.length} reqs, not 11) (C3)`,
    );

    // C6: liveRefresh when liveDrawn() returns null updates aria-rowcount and afterSpacer when
    // highWater shrinks.
    for (const target of [1100, 2100, 3100, 4100, 5100, 6100, 7100, 8100, 9100]) {
      await scrollBigToTarget(scrollView, target);
    }
    // Jump back into [2200, 6200) while highWater is 10,000, then append rows beyond 6,200.
    await scrollBigToTarget(scrollView, 3000);
    totalRows = 13_000;
    gen = "A4D3_C6";
    onBigChange?.({ path: "a4-d3-10k.csv", generation: "A4D3_C6" });
    tick(LIVE_COALESCE * 2);
    await settle();
    const gridTableC6 = find(scrollView.container, (el) => el.localName === "table");
    assert.equal(
      gridTableC6.getAttribute("aria-rowcount"),
      "13001",
      "liveDrawn null path updates table aria-rowcount to new total (C6)",
    );
    scrollView.handle.dispose();
    scrollView.container.remove();

    // C4 + C7 + B5: Empty budget pages in readSegment do NOT kill paging, non-budget jumps clear
    // stale reason="budget", and short byte-capped pages do not blank the visible viewport.
    let budgetEmptyOnce = false;
    let customMode = "budget";
    const baseCustomFetch = sdk.fetchPluginData;
    sdk.fetchPluginData = async (name, route, params, options) => {
      if (name === "table" && params?.path === "edge-c4-c7.csv" && route === "rows") {
        if (customMode === "budget") {
          const off = params.after ? Number(String(params.after).slice(4)) : 0;
          const lim = Number(params.limit ?? 200);
          if (off === 200 && budgetEmptyOnce) {
            budgetEmptyOnce = false;
            return {
              generation: "EDGE1",
              columns: ["n", "label"],
              rows: [],
              next_after: "off:200",
              complete: false,
              reason: "budget",
              truncated: false,
              count: null,
              count_complete: false,
              examined: 50_000,
            };
          }
          const rowsSlice = Array.from({ length: Math.min(lim, 7000 - off) }, (_, i) => ({
            key: `@${off + i + 1}`,
            cells: { n: off + i + 1, label: `row-${off + i + 1}` },
          }));
          const end = off + rowsSlice.length;
          const isTailBudget = end >= 5200 && off >= 4200;
          return {
            generation: "EDGE1",
            columns: ["n", "label"],
            rows: rowsSlice,
            next_after: end < 7000 ? `off:${end}` : null,
            complete: end >= 7000,
            reason: isTailBudget ? "budget" : null,
            truncated: false,
            count: null,
            count_complete: false,
            examined: isTailBudget ? 100_000 : null,
          };
        }
        // Short byte-capped page mode (20 rows per page) to test C7 + D4.
        const off = params.after ? Number(String(params.after).slice(4)) : 0;
        const lim = Math.min(20, Number(params.limit ?? 20));
        const rowsSlice = Array.from({ length: Math.min(lim, 3000 - off) }, (_, i) => ({
          key: `@${off + i + 1}`,
          cells: { n: off + i + 1, label: `row-${off + i + 1}` },
        }));
        const end = off + rowsSlice.length;
        return {
          generation: "SHORT1",
          columns: ["n", "label"],
          rows: rowsSlice,
          next_after: end < 3000 ? `off:${end}` : null,
          complete: end >= 3000,
          reason: null,
          truncated: false,
          count: 3000,
          count_complete: true,
          examined: null,
        };
      }
      if (name === "table" && params?.path === "edge-c4-c7.csv" && route === "schema") {
        return {
          table: "rows",
          generation: customMode === "budget" ? "EDGE1" : "SHORT1",
          default_columns: ["n", "label"],
          fields: [
            { name: "n", title: "n", type: "integer", sortable: true, filterable: true },
            { name: "label", title: "label", type: "text", sortable: true, filterable: true },
          ],
        };
      }
      return baseCustomFetch(name, route, params, options);
    };
    try {
      const edgeView = mount("edge-c4-c7.csv");
      edgeView.scroller.clientHeight = 352;
      await ready(edgeView);
      for (const target of [150, 1100, 2100, 3100, 4100, 5000]) {
        await scrollBigToTarget(edgeView, target);
      }
      // At tail, note mentions first 100,000 rows from budget tail.
      assert.ok(
        shown(edgeView).notes.some((n) => n.includes("100,000")),
        "tail shows budget examined note before jump",
      );
      // Jump to row 500: hits empty budget page once, continues cleanly, clears stale reason="budget"!
      budgetEmptyOnce = true;
      await scrollBigToTarget(edgeView, 500);
      assert.ok(
        !shown(edgeView).notes.some((n) => n.includes("first some rows")),
        "non-budget jump clears stale reason='budget' instead of rendering 'first some rows' (C4)",
      );
      // Subsequent scroll down MUST still page cleanly (not dead from empty budget page)!
      const tbodyEdge = find(edgeView.container, (el) => el.localName === "tbody");
      await scrollBigToTarget(edgeView, 1500);
      const mountedEdge = [...tbodyEdge.childNodes].filter((tr) => tr.dataset?.index !== undefined);
      assert.ok(
        mountedEdge.length > 0,
        "paging remains alive after empty budget page in readSegment (C4)",
      );
      edgeView.handle.dispose();
      edgeView.container.remove();

      // C7 + D4.2: Short byte-capped pages (20 rows/page) keep upward read-ahead bounded and
      // never blank the currently mounted visible viewport if MAX_SEGMENT_FETCH_PAGES hits early.
      customMode = "short";
      let shortPageReqs = 0;
      const shortFetch = sdk.fetchPluginData;
      sdk.fetchPluginData = async (name, route, params, options) => {
        if (name === "table" && params?.path === "edge-c4-c7.csv" && route === "rows") {
          shortPageReqs += 1;
        }
        return shortFetch(name, route, params, options);
      };
      const shortView = mount("edge-c4-c7.csv");
      shortView.scroller.clientHeight = 352;
      await ready(shortView);
      for (let target = 200; target <= 2600; target += 180) {
        await scrollBigToTarget(shortView, target);
      }
      const tbodyShort = find(shortView.container, (el) => el.localName === "tbody");
      shortPageReqs = 0;
      await scrollBigToTarget(shortView, 1800);
      const mountedShort = [...tbodyShort.childNodes].filter(
        (tr) => tr.dataset?.index !== undefined,
      );
      assert.ok(
        mountedShort.length > 0,
        "short byte-capped upward scroll never blanks viewport (C7)",
      );
      assert.ok(
        shortPageReqs <= 32,
        `short byte-capped upward scroll stays within MAX_SEGMENT_FETCH_PAGES (${shortPageReqs} <= 32) (D4.2)`,
      );
      shortView.handle.dispose();
      shortView.container.remove();
      sdk.fetchPluginData = shortFetch;

      // B5: An empty non-budget page with a stray next_after cursor breaks loadRows cleanly.
      let emptyLoopCalls = 0;
      sdk.fetchPluginData = async (name, route, params, options) => {
        if (name === "table" && params?.path === "edge-b5.csv" && route === "schema") {
          return {
            table: "rows",
            generation: "B5",
            default_columns: ["n"],
            fields: [{ name: "n", title: "n", type: "integer", sortable: true, filterable: true }],
          };
        }
        if (name === "table" && params?.path === "edge-b5.csv" && route === "rows") {
          emptyLoopCalls += 1;
          return {
            generation: "B5",
            columns: ["n"],
            rows: emptyLoopCalls === 1 ? [{ key: "@1", cells: { n: 1 } }] : [],
            next_after: "stuck-cursor",
            complete: false,
            reason: null,
            truncated: false,
            count: 50,
            count_complete: true,
            examined: null,
          };
        }
        return baseCustomFetch(name, route, params, options);
      };
      const b5View = mount("edge-b5.csv");
      b5View.scroller.clientHeight = 352;
      await ready(b5View);
      assert.equal(
        emptyLoopCalls,
        2,
        "loadRows breaks immediately on empty non-budget next_after (B5)",
      );
      b5View.handle.dispose();
      b5View.container.remove();
    } finally {
      sdk.fetchPluginData = baseCustomFetch;
    }
  } finally {
    sdk.fetchPluginData = originalFetch;
    if (originalWatch) {
      sdk.watchFile = originalWatch;
    } else {
      delete sdk.watchFile;
    }
    pageWindow.navigator = originalClipboard;
  }

  async function scrollBigToTarget(view, rowIndex) {
    view.scroller.scrollTop = rowIndex * 32;
    dispatch(view.scroller, "scroll");
    tick(16);
    await settle();
    tick(16);
    await settle();
  }
}

async function subtables({ recordSteps = true } = {}) {
  const emitStep = (name, value) => {
    if (recordSteps) {
      step(name, value);
    }
  };
  // 1. Model invariants for subtable cells, column widths, and export values.
  const factsField = { name: "facts", type: "json" };
  const zeroView = model.presentCell(
    { subtable: { count: 0, columns: ["metric", "amount"] } },
    factsField,
  );
  assert.equal(zeroView.kind, "subtable");
  assert.equal(zeroView.text, "0");
  assert.equal(zeroView.tip, null);
  assert.equal(zeroView.literal, false);

  const singleView = model.presentCell(
    {
      subtable: {
        count: 1,
        columns: ["metric"],
        target: { path: "archive/sets/alpha.json", table: "/data/facts" },
      },
    },
    factsField,
  );
  assert.equal(singleView.text, "1 row");
  assert.equal(singleView.tip, "Open 1 row as table · metric");

  const manyView = model.presentCell(
    {
      subtable: {
        count: 14,
        columns: ["c1", "c2", "c3", "c4", "c5", "c6", "c7"],
        target: { path: "archive/sets/alpha.json", table: "/data/facts" },
      },
    },
    factsField,
  );
  assert.equal(manyView.text, "14 rows");
  assert.equal(manyView.tip, "Open 14 rows as table · c1, c2, c3, c4, c5, c6, …");

  const inlineView = model.presentCell(
    { subtable: { count: 3, columns: ["metric", "amount"] } },
    factsField,
  );
  assert.equal(inlineView.text, "3 rows");
  assert.equal(inlineView.tip, "View 3 rows in record · metric, amount");
  assert.equal(inlineView.subtable.target, null);

  const widths = model.columnWidths(
    ["facts"],
    [
      {
        key: "r.1",
        cells: {
          facts: {
            subtable: {
              count: 1250,
              columns: ["metric"],
              target: { path: "a.json", table: "/facts" },
            },
          },
        },
      },
    ],
    [factsField],
  );
  assert.equal(widths.widths.facts, 12);
  assert.deepEqual(
    model.cellExportValue({ subtable: { count: 0, columns: ["metric"] } }, factsField),
    [],
  );
  assert.deepEqual(
    model.cellExportValue(
      { subtable: { count: 1, columns: ["metric"], preview_rows: [{ metric: "rev" }] } },
      factsField,
    ),
    [{ metric: "rev" }],
  );

  // 2. Parent grid with addressable target chip, empty zero cell, and non-target inline chip.
  const parentScope = { path: "archive/sets", table: "fact_sets" };
  const alphaPath = "archive/sets/alpha.json";
  const respond = (scope, route, params, body) => {
    answers[keyOf(route, { ...scope, ...params })] = { status: 200, body };
  };
  const parentFields = [
    { name: "name", type: "text", sortable: true, filterable: true },
    { name: "facts", type: "json" },
    { name: "notes", type: "json" },
  ];
  const rowAlpha = {
    key: "r.alpha",
    cells: {
      name: "Alpha",
      facts: {
        subtable: {
          count: 14,
          columns: ["metric", "amount", "unit"],
          target: { path: alphaPath, table: "/data/facts" },
        },
      },
      notes: {
        subtable: {
          count: 2,
          columns: ["author", "note"],
          target: { path: alphaPath, table: "/data/notes" },
        },
      },
    },
  };
  const rowBeta = {
    key: "r.beta",
    cells: {
      name: "Beta",
      facts: { subtable: { count: 0, columns: ["metric", "amount", "unit"] } },
      notes: { subtable: { count: 0, columns: ["author", "note"] } },
    },
  };
  const rowGamma = {
    key: "r.gamma",
    cells: {
      name: "Gamma",
      facts: { subtable: { count: 3, columns: ["metric", "amount"] } },
      notes: { subtable: { count: 0, columns: ["author", "note"] } },
    },
  };
  respond(parentScope, "schema", {}, { table: parentScope.table, fields: parentFields });
  respond(
    parentScope,
    "rows",
    { limit: 200 },
    {
      columns: ["name", "facts", "notes"],
      rows: [rowAlpha, rowBeta, rowGamma],
      count: 3,
      count_complete: true,
      complete: true,
    },
  );
  const xssText = "<img src=x onerror=alert(1)>";
  respond(
    parentScope,
    "record",
    { key: "r.alpha" },
    {
      key: "r.alpha",
      positional: false,
      label: "Alpha",
      referenced_by: [],
      cells: {
        name: "Alpha",
        facts: {
          subtable: {
            count: 14,
            columns: ["metric", "amount", "unit"],
            target: { path: alphaPath, table: "/data/facts" },
            preview_rows: Array.from({ length: 5 }, (_, i) => ({
              metric: `m${i + 1}`,
              amount: (i + 1) * 10,
              unit: "USD",
            })),
          },
        },
        notes: {
          subtable: {
            count: 2,
            columns: ["author", "note"],
            target: { path: alphaPath, table: "/data/notes" },
            preview_rows: [
              { author: "Ada", note: xssText },
              { author: "Bob", note: "verified" },
            ],
          },
        },
      },
    },
  );
  respond(
    parentScope,
    "record",
    { key: "r.beta" },
    {
      key: "r.beta",
      positional: false,
      label: "Beta",
      referenced_by: [],
      cells: rowBeta.cells,
    },
  );
  respond(
    parentScope,
    "record",
    { key: "r.gamma" },
    {
      key: "r.gamma",
      positional: false,
      label: "Gamma",
      referenced_by: [],
      cells: {
        name: "Gamma",
        facts: {
          subtable: {
            count: 3,
            columns: ["metric", "amount"],
            preview_rows: [
              { metric: "users", amount: 420 },
              { metric: "churn", amount: 2 },
              { metric: "nps", amount: 61 },
            ],
          },
        },
        notes: { subtable: { count: 0, columns: ["author", "note"] } },
      },
    },
  );

  const openedTargets = [];
  const parentView = mount(parentScope.path, "table=fact_sets", {
    table: parentScope.table,
    tableLabel: "Fact Sets",
    catalogAddress: { path: parentScope.path },
    openCollectionAddress: (target, options) => {
      openedTargets.push({ target, state: options?.state ?? null });
    },
  });
  await ready(parentView);

  const gridRows = rowsOf(parentView);
  const alphaChip = find(gridRows[0], hasClass("table-subtable"));
  const betaZero = find(gridRows[1], hasClass("table-subtable-zero"));
  const gammaInlineChip = find(gridRows[2], hasClass("table-subtable-inline"));
  assert.equal(alphaChip.textContent, "14 rows");
  assert.equal(
    alphaChip.getAttribute("href"),
    "/view/archive/sets/alpha.json?table=%2Fdata%2Ffacts",
  );
  assert.equal(alphaChip.dataset.tipText, "Open 14 rows as table · metric, amount, unit");
  assert.equal(betaZero.localName, "span");
  assert.equal(betaZero.textContent, "0");
  assert.equal(find(gridRows[1], hasClass("table-subtable")), null);
  assert.equal(gammaInlineChip.textContent, "3 rows");
  assert.equal(gammaInlineChip.dataset.tipText, "View 3 rows in record · metric, amount");

  // Cmd+Click preserves native new-tab link behavior.
  const cmdClick = click(alphaChip, { metaKey: true });
  assert.equal(cmdClick.prevented, false);
  assert.equal(openedTargets.length, 0);

  // Keyboard roving focus: Right moves onto the chip, Enter follows it with ephemeral return state.
  gridRows[0].focus();
  key(gridRows[0], "ArrowRight");
  key(documentStandIn.activeElement, "ArrowRight");
  assert.equal(documentStandIn.activeElement, alphaChip);
  key(alphaChip, "Enter");
  assert.equal(openedTargets.length, 1);
  const drillCall = openedTargets[0];
  assert.deepEqual(drillCall.target, { path: alphaPath, query: "table=%2Fdata%2Ffacts" });
  assert.deepEqual(drillCall.state, {
    metabrowserTableReturn: {
      label: "Fact Sets",
      path: parentScope.path,
      query: "table=fact_sets",
    },
  });
  emitStep("grid subtable chips and keyboard drill-down", {
    targetChip: {
      text: alphaChip.textContent,
      href: alphaChip.getAttribute("href"),
      tip: alphaChip.dataset.tipText,
    },
    zeroCell: { tag: betaZero.localName, text: betaZero.textContent },
    inlineChip: { text: gammaInlineChip.textContent, tip: gammaInlineChip.dataset.tipText },
    cmdClickPrevented: cmdClick.prevented,
    keyboardDrill: drillCall,
  });

  // Clicking a non-target inline chip opens that row's Record Detail directly.
  click(gammaInlineChip);
  await settle();
  const gammaRecord = find(parentView.container, hasClass("table-record"));
  assert.equal(gammaRecord.hidden, false);
  const gammaSubRows = findAll(gammaRecord, (n) => n.localName === "tbody")[0].childNodes.length;
  assert.equal(gammaSubRows, 3);
  assert.equal(find(gammaRecord, hasClass("table-subtable-open")), null);
  key(documentStandIn.activeElement, "Escape");
  await settle();
  assert.equal(gammaRecord.hidden, true);

  // 3. Record Detail for Alpha (>10 preview + <=10 inline with raw JSON toggle & safe text nodes).
  click(find(rowsOf(parentView)[0], hasClass("table-row-link")));
  await settle();
  const alphaRecPane = find(parentView.container, hasClass("table-record"));
  const subTables = findAll(alphaRecPane, hasClass("table-record-subtable"));
  assert.equal(subTables.length, 2);
  const previewRowsCount = find(subTables[0], (n) => n.localName === "tbody").childNodes.length;
  const inlineRowsCount = find(subTables[1], (n) => n.localName === "tbody").childNodes.length;
  assert.equal(previewRowsCount, 5);
  assert.equal(inlineRowsCount, 2);
  assert.equal(
    find(subTables[1], (n) => n.localName === "img"),
    null,
  );
  assert.ok(subTables[1].textContent.includes(xssText));
  const summaryText = text(find(alphaRecPane, hasClass("table-record-subtable-summary")));
  assert.equal(summaryText, "Showing 5 of 14 rows");
  const openLinks = findAll(alphaRecPane, hasClass("table-subtable-open"));
  assert.equal(openLinks[0].textContent, "Open full table");
  assert.equal(openLinks[0].classes.has("btn"), true);
  assert.equal(openLinks[1].textContent, "Open as table");
  assert.equal(openLinks[1].classes.has("btn"), false);
  const rawToggle = find(alphaRecPane, hasClass("table-subtable-raw-toggle"));
  const rawPre = find(alphaRecPane, hasClass("table-record-subtable-raw"));
  assert.equal(rawPre.hidden, true);
  click(rawToggle);
  assert.equal(rawPre.hidden, false);
  assert.equal(rawToggle.textContent, "Hide raw JSON");
  click(rawToggle);
  assert.equal(rawPre.hidden, true);

  // Beta Record Detail renders Empty (0 rows).
  key(documentStandIn.activeElement, "Escape");
  await settle();
  click(find(rowsOf(parentView)[1], hasClass("table-row-link")));
  await settle();
  const emptyText = text(find(parentView.container, hasClass("table-record-subtable-empty")));
  assert.equal(emptyText, "Empty (0 rows)");
  emitStep("record detail subtable tiers", {
    gammaInlineRows: gammaSubRows,
    alphaPreviewRows: previewRowsCount,
    alphaPreviewSummary: summaryText,
    alphaPreviewCta: openLinks[0].textContent,
    alphaInlineRows: inlineRowsCount,
    alphaInlineLink: openLinks[1].textContent,
    alphaXssRenderedAsText: find(subTables[1], (n) => n.localName === "img") === null,
    betaEmpty: emptyText,
  });
  parentView.handle.dispose();
  parentView.container.remove();

  // 4. Child wrapped table: ephemeral history.state return nav, cold load fallback, and sibling switcher.
  const childScope = { path: alphaPath, table: "/data/facts" };
  respond(
    childScope,
    "schema",
    {},
    {
      table: childScope.table,
      fields: [
        { name: "metric", type: "text", sortable: true, filterable: true },
        { name: "amount", type: "integer", sortable: true, filterable: true, numeric: true },
      ],
    },
  );
  respond(
    childScope,
    "rows",
    { limit: 200 },
    {
      columns: ["metric", "amount"],
      rows: [
        { key: "@1", cells: { metric: "m1", amount: 10 } },
        { key: "@2", cells: { metric: "m2", amount: 20 } },
      ],
      count: 2,
      count_complete: true,
      complete: true,
    },
  );
  respond(
    childScope,
    "rows",
    { limit: 200, q: "m1" },
    {
      columns: ["metric", "amount"],
      rows: [{ key: "@1", cells: { metric: "m1", amount: 10 } }],
      count: 1,
      count_complete: true,
      complete: true,
    },
  );
  respond(
    childScope,
    "rows",
    { limit: 200, order: "asc", sort: "amount" },
    {
      columns: ["metric", "amount"],
      rows: [
        { key: "@1", cells: { metric: "m1", amount: 10 } },
        { key: "@2", cells: { metric: "m2", amount: 20 } },
      ],
      count: 2,
      count_complete: true,
      complete: true,
    },
  );
  const siblings = [
    { id: "/data/facts", label: "data / facts", estimate: 14 },
    { id: "/data/notes", label: "data / notes", estimate: 2 },
  ];

  // 4a. Drilled-down load: history has parent entry + pushed child entry with return state.
  entries.splice(0);
  position = -1;
  await sdk.navigation.open({ path: parentScope.path, query: "table=fact_sets" });
  await sdk.navigation.open(
    { path: alphaPath, query: "table=%2Fdata%2Ffacts" },
    { state: drillCall.state },
  );
  const childNavCalls = [];
  const childHost = new Element("div");
  documentStandIn.body.append(childHost);
  const childHandle = mountTable(
    childHost,
    {
      path: alphaPath,
      table: "/data/facts",
      tableLabel: "data / facts",
      catalogAddress: { path: alphaPath },
      catalogLabel: "Values",
      siblingTables: siblings,
      openCollectionAddress: (target) => childNavCalls.push(target),
    },
    { sdk, window: pageWindow, history, location, document: documentStandIn },
  );
  await childHandle.ready;
  await settle();
  const returnLink = find(childHost, hasClass("table-return-link"));
  assert.equal(text(returnLink), "← Fact Sets");

  // Search replace preserves history.state.metabrowserTableReturn.
  const childSearch = find(childHost, hasClass("table-search"));
  childSearch.value = "m1";
  dispatch(childSearch, "keydown", { key: "Enter" });
  await settle();
  assert.equal(history.state?.metabrowserTableReturn?.label, "Fact Sets");

  // Clicking ← Fact Sets on the initial entry runs history.back() directly to parent entry.
  const posBeforeBack = position;
  click(returnLink);
  assert.equal(position, posBeforeBack - 1);
  assert.equal(sdk.navigation.current().path, parentScope.path);
  assert.equal(childNavCalls.length, 0);
  childHandle.dispose();
  childHost.remove();

  // 4b. After pushing an intra-table sort (clearing return state on current entry), ← Fact Sets
  // falls back to openCollectionAddress instead of only popping the sort.
  entries.splice(0);
  position = -1;
  await sdk.navigation.open({ path: parentScope.path, query: "table=fact_sets" });
  await sdk.navigation.open(
    { path: alphaPath, query: "table=%2Fdata%2Ffacts" },
    { state: drillCall.state },
  );
  const fallbackCalls = [];
  const fallbackHost = new Element("div");
  documentStandIn.body.append(fallbackHost);
  const fallbackHandle = mountTable(
    fallbackHost,
    {
      path: alphaPath,
      table: "/data/facts",
      tableLabel: "data / facts",
      catalogAddress: { path: alphaPath },
      catalogLabel: "Values",
      siblingTables: siblings,
      openCollectionAddress: (target) => fallbackCalls.push(target),
    },
    { sdk, window: pageWindow, history, location, document: documentStandIn },
  );
  await fallbackHandle.ready;
  await settle();
  click(headerButton({ container: fallbackHost }, "amount"));
  await settle();
  assert.equal(history.state, null);
  click(find(fallbackHost, hasClass("table-return-link")));
  assert.deepEqual(fallbackCalls, [{ path: parentScope.path, query: "table=fact_sets" }]);
  fallbackHandle.dispose();
  fallbackHost.remove();

  // 4c. Cold/bookmarked load (no history.state) shows ← Values + multi-array sibling switcher.
  const siblingNavCalls = [];
  const coldView = mount(alphaPath, "table=%2Fdata%2Ffacts", {
    table: "/data/facts",
    tableLabel: "data / facts",
    catalogAddress: { path: alphaPath },
    catalogLabel: "Values",
    siblingTables: siblings,
    openCollectionAddress: (target) => siblingNavCalls.push(target),
  });
  await ready(coldView);
  const coldBack = find(coldView.container, hasClass("table-catalog-link"));
  assert.equal(text(coldBack), "← Values");
  const switcher = find(coldView.container, hasClass("table-sibling-switcher"));
  assert.equal(text(switcher).replace(/▾$/, "").trim(), "data / facts");
  click(switcher);
  const siblingMenu = find(coldView.container, (node) => node.dataset?.menu === "sibling");
  const options = findAll(siblingMenu, hasClass("table-sibling-option"));
  assert.equal(options.length, 2);
  assert.equal(options[0].getAttribute("aria-current"), "page");
  assert.equal(options[1].getAttribute("aria-current"), null);
  assert.equal(click(options[1], { metaKey: true }).prevented, false);
  assert.equal(siblingNavCalls.length, 0);
  click(options[1]);
  assert.deepEqual(siblingNavCalls, [{ path: alphaPath, query: "table=%2Fdata%2Fnotes" }]);
  emitStep("return navigation and sibling table switcher", {
    drilledReturnLabel: "← Fact Sets",
    searchPreservedReturnState: true,
    initialReturnUsedHistoryBack: true,
    afterSortFallbackTarget: fallbackCalls[0],
    coldLoadLabel: text(coldBack),
    siblingOptions: options.map((opt) => ({
      label: text(find(opt, hasClass("menu-item-label"))),
      count: text(find(opt, hasClass("chip-menu-count"))),
      current: opt.getAttribute("aria-current") === "page",
    })),
    switchedSibling: siblingNavCalls[0],
  });
  coldView.handle.dispose();
  coldView.container.remove();
  takeRequests();
}

async function main() {
  model = await import(pathToFileURL(path.join(plugin, "table-model.js")).href);
  const view = await import(pathToFileURL(path.join(plugin, "table-view.js")).href);
  ({ mountTable, LIVE_COALESCE_MS: LIVE_COALESCE } = view);
  placeSaveMs = view.PLACE_SAVE_MS;
  if (process.argv[2] === "record-links") {
    await recordLinks();
    process.stdout.write(`${JSON.stringify(transcript, null, 2)}\n`);
    return;
  }
  if (process.argv[2] === "relationships") {
    await relationshipFilter();
    process.stdout.write(`${JSON.stringify(transcript, null, 2)}\n`);
    return;
  }
  if (process.argv[2] === "subtables") {
    await subtables();
    process.stdout.write(`${JSON.stringify(transcript, null, 2)}\n`);
    return;
  }
  await collectionRefreshInvariant();
  modelInvariants();
  liveInvariants();
  await wholeTable();
  await retainedDestinations();
  await refusals();
  await windowedTable();
  await placeAndHistory();
  await bounds();
  await recordLists();
  await recordActionInvariant();
  await liveTable();
  await liveWindowTable();
  await liveEdgeRegressions();
  await tableErgonomicsAndResilienceInvariants();
  await boundedRetentionAndRebasingInvariants();
  await subtables({ recordSteps: false });
  step("requests asked of the server", { unrecorded });
  assert.deepEqual(unrecorded, [], "every request the page made is recorded");
  // Every scenario runs either way; the transcript prints the live table's steps as a
  // command of their own (`live`), and the rest without an argument.
  const live = process.argv[2] === "live";
  const printed = Object.fromEntries(
    Object.entries(transcript).filter(([name]) => name.startsWith("live") === live),
  );
  process.stdout.write(`${JSON.stringify(printed, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
