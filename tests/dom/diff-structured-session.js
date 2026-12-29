// Browserless session: a changed YAML or JSON file's Rendered view in a pull request's
// Changes, through the production code: builtin_plugins/diff/diff-structured.js, the
// views of diff-markdown.js (`createMarkdownViews`), and the core structured-preview.js
// and structured-tree.js. It covers which rows a merged tree has, which open first, what
// a click opens, closes or pages in, how a row is marked in the shared Values grid
// (`table.data-grid.structured-node-grid`), and the page around the grid: the chooser, a
// refusal falling back to Source, a missing renderer, and disposal.
//
// The trees in the transcript are the server's, recorded in
// tests/fixtures/diff-structured-responses.json by tests/test_diff_structured_session.py;
// the focused checks below build their own. The page is a small element tree that records
// what the production code builds. The only markup it reads is a grid's `<tr>` rows, which
// it parses back into real elements and refuses anything else, so a check that rows are
// replaced and not rebuilt compares the elements themselves. Prints the transcript
// tests/golden/cli-ui-diff-structured.tryscript.md pins.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = process.argv[2] ?? path.resolve(__dirname, "../..");
const plugins = path.join(root, "src/metabrowser/builtin_plugins");
const recording = JSON.parse(
  fs.readFileSync(path.join(root, "tests/fixtures/diff-structured-responses.json"), "utf8"),
);

// The structured helpers are classic scripts that publish on the global object, read here
// as the page reads them from the structured plugin's exports (`mb.plugins.load`).
require(path.join(plugins, "../static/structured-preview.js"));
require(path.join(plugins, "../static/structured-tree.js"));
const tree = globalThis.__structuredTree;
const preview = globalThis.__structuredPreview;
const helpers = {
  materializeRows: tree.materializeRows,
  calculateOptimalExpansion: preview.calculateOptimalExpansion,
  formatValue: preview.formatValue,
  generateStructuredPreview: preview.generateStructuredPreview,
  expansion: tree.expansion,
};

// ── The page: elements that record what the production code builds ─────────

class ClassList {
  constructor(owner) {
    this.owner = owner;
  }

  get names() {
    return this.owner.className.split(" ").filter(Boolean);
  }

  add(...names) {
    this.owner.className = [...new Set([...this.names, ...names])].join(" ");
  }

  remove(name) {
    this.owner.className = this.names.filter((each) => each !== name).join(" ");
  }

  toggle(name, force) {
    const on = force ?? !this.names.includes(name);
    if (on) {
      this.add(name);
    } else {
      this.remove(name);
    }
    return on;
  }

  contains(name) {
    return this.names.includes(name);
  }
}

const ENTITIES = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };
const unescapeHtml = (value) =>
  value.replace(/&(?:amp|lt|gt|quot|#39);/g, (each) => ENTITIES[each]);

const ROW_TOKEN = /<(\/)?(tr|th|td|div|span|button)((?:\s+[\w-]+(?:="[^"]*")?)*)>|([^<]+)/g;

/** A Values grid's markup as the elements a page parses it into: `<tr>` rows only. */
function parseRows(html) {
  const built = [];
  const stack = [];
  let consumed = 0;
  for (const match of html.matchAll(ROW_TOKEN)) {
    assert.equal(match.index, consumed, `a grid's markup holds only rows: ${html.slice(consumed)}`);
    consumed = match.index + match[0].length;
    if (match[4] !== undefined) {
      assert.ok(stack.length > 0, `stray text outside row: ${match[4]}`);
      const node = new PageElement("#text");
      node.text = unescapeHtml(match[4]);
      stack[stack.length - 1].append(node);
      continue;
    }
    const closing = Boolean(match[1]);
    const tag = match[2];
    if (closing) {
      const closed = stack.pop();
      assert.ok(closed && closed.tagName === tag.toUpperCase(), `mismatched </${tag}>`);
      continue;
    }
    const node = element(tag);
    for (const [, name, value] of match[3].matchAll(/\s+([\w-]+)(?:="([^"]*)")?/g)) {
      if (name === "class") {
        node.className = unescapeHtml(value ?? "");
      } else if (name === "hidden") {
        node.hidden = true;
        node.setAttribute("hidden", value ?? "");
      } else {
        node.setAttribute(name, unescapeHtml(value ?? ""));
      }
    }
    if (stack.length === 0) {
      assert.equal(tag, "tr", `top-level grid markup must be <tr>, got <${tag}>`);
      built.push(node);
    } else {
      stack[stack.length - 1].append(node);
    }
    stack.push(node);
  }
  assert.equal(consumed, html.length, `a grid's markup holds only rows: ${html.slice(consumed)}`);
  assert.equal(stack.length, 0, "unclosed tag in grid markup");
  return built;
}

const page = { activeElement: null };

class PageElement {
  constructor(tag) {
    this.nodeType = tag === "#text" ? 3 : 1;
    this.tagName = tag.toUpperCase();
    this.className = "";
    this.classList = new ClassList(this);
    this.childNodes = [];
    this.parentElement = null;
    this.attributes = new Map();
    this.listeners = new Map();
    this.dataset = {};
    this.hidden = false;
    this.open = false;
    this.disabled = false;
    this.text = "";
    this.id = "";
    this.tabIndex = -1;
  }

  get children() {
    return this.childNodes.filter((node) => node.nodeType === 1);
  }

  get textContent() {
    return this.nodeType === 3
      ? this.text
      : this.childNodes.map((node) => node.textContent).join("");
  }

  set textContent(value) {
    if (this.nodeType === 3) {
      this.text = String(value);
      return;
    }
    this.childNodes = [];
    if (value) {
      const node = new PageElement("#text");
      node.text = String(value);
      this.append(node);
    }
  }

  get nextElementSibling() {
    const siblings = this.parentElement?.children ?? [];
    return siblings[siblings.indexOf(this) + 1] ?? null;
  }

  append(...nodes) {
    for (const node of nodes) {
      node.remove();
      node.parentElement = this;
      this.childNodes.push(node);
    }
  }

  replaceChildren(...nodes) {
    for (const node of this.childNodes) {
      node.parentElement = null;
    }
    this.childNodes = [];
    this.append(...nodes);
  }

  #insert(offset, nodes) {
    const parent = this.parentElement;
    for (const node of nodes) {
      node.remove();
      node.parentElement = parent;
    }
    parent.childNodes.splice(parent.childNodes.indexOf(this) + offset, 0, ...nodes);
  }

  after(...nodes) {
    this.#insert(1, nodes);
  }

  before(...nodes) {
    this.#insert(0, nodes);
  }

  prepend(...nodes) {
    for (const node of nodes) {
      node.remove();
      node.parentElement = this;
    }
    this.childNodes.unshift(...nodes);
  }

  remove() {
    const parent = this.parentElement;
    if (parent !== null) {
      parent.childNodes.splice(parent.childNodes.indexOf(this), 1);
      this.parentElement = null;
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

  addEventListener(name, listener) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }

  removeEventListener(name, listener) {
    this.listeners.set(
      name,
      (this.listeners.get(name) ?? []).filter((each) => each !== listener),
    );
  }

  contains(node) {
    for (let at = node; at; at = at.parentElement) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }

  matches(selector) {
    if (selector.startsWith(".")) {
      return this.classList.contains(selector.slice(1));
    }
    if (selector === "a[href]") {
      return this.tagName === "A" && this.getAttribute("href") !== null;
    }
    if (selector === "button[data-chip-value]") {
      return this.tagName === "BUTTON" && this.dataset.chipValue !== undefined;
    }
    return /^[a-z]+$/.test(selector) && this.tagName === selector.toUpperCase();
  }

  closest(selector) {
    for (let at = this; at; at = at.parentElement) {
      if (at.nodeType === 1 && at.matches(selector)) {
        return at;
      }
    }
    return null;
  }

  *walk() {
    for (const child of this.children) {
      yield child;
      yield* child.walk();
    }
  }

  querySelectorAll(selector) {
    return [...this.walk()].filter((node) => node.matches(selector));
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }

  focus() {
    page.activeElement = this;
  }

  // Markup is written in two places only: the chip family's chooser, as the shared
  // stand-in below spells it, and a Values grid's `<tbody>` rows.
  set innerHTML(spec) {
    if (typeof spec === "object") {
      this.replaceChildren(
        ...spec.options.map((option) => {
          const chip = element("button");
          chip.dataset.chipValue = option.value;
          chip.textContent = option.label;
          chip.setAttribute("aria-checked", String(spec.value === option.value));
          return chip;
        }),
      );
      this.label = spec.label;
      return;
    }
    assert.equal(this.tagName, "TBODY", `markup written into ${this.tagName}`);
    this.replaceChildren(...parseRows(spec));
  }

  insertAdjacentHTML(position, html) {
    const rows = parseRows(html);
    if (position === "beforebegin") {
      this.before(...rows);
    } else {
      assert.equal(position, "beforeend");
      assert.equal(this.tagName, "TBODY", "rows go into a grid's tbody");
      this.append(...rows);
    }
  }
}

const element = (tag) => new PageElement(tag);
page.createElement = element;
globalThis.document = page;

// The views' observer of files near the viewport; the other, of chunks of rendered
// Markdown not drawn yet, looks above as well as below, and no tree file has one.
let observer;
globalThis.IntersectionObserver = class {
  constructor(notify, options) {
    if (options.rootMargin.startsWith("0px ")) {
      observer = this;
    }
    this.notify = notify;
    this.options = options;
    this.observed = [];
  }

  observe(target) {
    this.observed.push(target);
  }

  disconnect() {
    this.observed = [];
  }
};

/** A click on *target*, heard by it and each element it is in, as an event bubbles. */
function click(target) {
  const event = { type: "click", target };
  for (let at = target; at; at = at.parentElement) {
    for (const listener of at.listeners.get("click") ?? []) {
      listener(event);
    }
  }
}

async function settle() {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

// ── What a step prints ──────────────────────────────────────────────────────

/** Visible text of *node*, omitting screen-reader labels, hidden previews, and chevrons. */
function visibleText(node) {
  if (node.nodeType === 3) {
    return node.text;
  }
  if (
    node.hidden ||
    node.classList.contains("sr-only") ||
    node.classList.contains("structured-branch-chevron")
  ) {
    return "";
  }
  const parts = node.childNodes.map(visibleText).filter(Boolean);
  if (
    node.classList.contains("structured-branch-toggle") ||
    node.classList.contains("structured-page-continuation")
  ) {
    return parts.join(" ");
  }
  return parts.join("");
}

/** A row's text as a reader sees it: `key: value` when keyed, or `value` alone. */
function rowText(row) {
  const th = row.children.find((cell) => cell.tagName === "TH");
  const td = row.children.find((cell) => cell.tagName === "TD");
  const key = th ? visibleText(th).trim() : "";
  const val = td ? visibleText(td).trim() : "";
  return key ? `${key}: ${val}` : val;
}

/** A drawn grid row: its depth, change, state, and visible text. */
function line(row) {
  const content = row.querySelector(".structured-row-content");
  const style = content?.getAttribute("style") ?? "";
  const match = /\+\s*(\d+)\s*\*\s*var\(--tree-indent\)/.exec(style);
  const depth = match ? Number(match[1]) : 0;
  const names = row.classList.names;
  const change = names.includes("diff-structured-added")
    ? "added"
    : names.includes("diff-structured-removed")
      ? "removed"
      : names.includes("diff-structured-modified")
        ? "modified"
        : "context";
  const toggle = row.querySelector(".structured-branch-toggle");
  const state = names.includes("diff-structured-more")
    ? "more"
    : toggle
      ? toggle.classList.contains("expanded")
        ? "open"
        : "closed"
      : row.querySelector(".tok-summary")
        ? "empty"
        : "leaf";
  return `${"  ".repeat(depth)}${change} ${state} ${rowText(row)}`;
}

function tableOf(container) {
  const table = container.children.find((node) => node.tagName === "TABLE");
  assert.ok(table, "a structured diff renders a <table>");
  assert.ok(table.classList.contains("data-grid"), "table has .data-grid");
  assert.ok(table.classList.contains("structured-node-grid"), "table has .structured-node-grid");
  assert.ok(table.classList.contains("diff-structured-grid"), "table has .diff-structured-grid");
  return table;
}

function tbodyOf(container) {
  return tableOf(container).children.find((node) => node.tagName === "TBODY");
}

function rowsOf(container) {
  return tbodyOf(container).children;
}

/** What a mounted grid draws: its note if any, its column headers, and its rows. */
function drawn(container) {
  const lines = [];
  for (const node of container.children) {
    if (node.tagName === "P") {
      lines.push(`note: ${node.textContent}`);
    } else {
      assert.equal(node.tagName, "TABLE", `a structured diff holds ${node.tagName}`);
      const thead = node.children.find((child) => child.tagName === "THEAD");
      const headers = thead.children[0].children.map((cell) => cell.textContent);
      lines.push(`headers: ${headers.join(" | ")}`);
      lines.push(...node.children.find((child) => child.tagName === "TBODY").children.map(line));
    }
  }
  return lines;
}

/** The interactive button (branch toggle or More…) on the first row starting with *text*. */
function triggerNamed(container, text) {
  const found = rowsOf(container).find((row) => rowText(row).startsWith(text));
  assert.ok(found, `no row reads ${text}`);
  const button =
    found.querySelector(".structured-branch-toggle") ??
    found.querySelector(".diff-structured-more-btn");
  assert.ok(button, `row ${text} has no interactive button`);
  return button;
}

// ── The story ───────────────────────────────────────────────────────────────

async function main() {
  const structured = await import(
    pathToFileURL(path.join(plugins, "diff/diff-structured.js")).href
  );
  const markdown = await import(pathToFileURL(path.join(plugins, "diff/diff-markdown.js")).href);
  const { ROW_BUDGET, PAGE, diffRows, initialExpansion, isStructuredProjection, renderRowHtml } =
    structured;
  const { mountStructuredDiff } = structured;

  const steps = [];
  const clock = { now: () => 0, later: () => 0, cancel: () => {} };
  const controls = { groupHtml: (spec) => spec, bind: () => () => {} };

  /**
   * Mount *names* through the page's views, as a pull request's Changes does, with
   * *ensureStructured* for the renderer, and draw the first screen.
   */
  async function mount(names, ensureStructured) {
    const requests = [];
    const asked = { structured: 0 };
    const views = markdown.createMarkdownViews({
      controls,
      load: async (fileId) => {
        requests.push(fileId);
        return structuredClone(recording[fileId]);
      },
      ensureInert: async () => undefined,
      ensureStructured: async () => {
        asked.structured += 1;
        return ensureStructured();
      },
      loadStyles: async () => {},
      mutate: (change) => change(),
      ...clock,
    });
    const diff = element("div");
    const files = names.map((name) => {
      const format = markdown.renderedFormat({
        availability: "ready",
        new: { entry_type: "file", path: name },
      });
      const section = element("section");
      const bar = element("div");
      const toggle = element("button");
      const end = element("div");
      bar.append(toggle, end);
      const source = element("div");
      source.id = `diff-file-${name}`;
      section.append(bar, source);
      diff.append(section);
      views.add({ section, bar, end, toggle, source, id: name, format });
      const [, control] = end.childNodes;
      const [, , rendered] = section.childNodes;
      return { name, section, bar, source, control, rendered };
    });
    await settle();
    const before = asked.structured;
    views.observe(diff, null);
    observer.notify(files.map((file) => ({ target: file.section, isIntersecting: true })));
    await settle();
    return { views, files, requests, asked, before };
  }

  /** A file as a step prints it: its chooser, what its body shows, and its rows. */
  function describe(file) {
    const chips = file.control.children.map(
      (chip) => `${chip.getAttribute("aria-checked") === "true" ? "*" : ""}${chip.textContent}`,
    );
    const shows = !file.rendered.hidden ? "rendered" : !file.source.hidden ? "source" : "nothing";
    return {
      chooser: file.control.hidden ? "none" : `${file.control.label}: ${chips.join(" | ")}`,
      shows,
      ...(shows === "rendered" ? { rows: drawn(file.rendered) } : {}),
    };
  }

  const names = Object.keys(recording);
  const page1 = await mount(names, async () => helpers);
  steps.push({
    step: "the first screen: each file asked for in turn, and a tree's renderer once",
    "renderer asked before the first answer": page1.before,
    "renderer asked in all": page1.asked.structured,
    requests: page1.requests,
    files: Object.fromEntries(page1.files.map((file) => [file.name, describe(file)])),
  });
  assert.equal(page1.before, 1, "the structured renderer is asked for when its file is added");
  assert.equal(page1.asked.structured, 1, "every load awaits the one request for it");

  const config = page1.files.find((file) => file.name === "config/app.yaml");
  const show = (step) => steps.push({ step, rows: drawn(config.rendered) });

  page1.views.show("current");
  const excerpt = drawn(config.rendered);
  assert(excerpt.some((entry) => entry.includes("db: removed")));
  assert(!excerpt.some((entry) => entry.includes("postgres") || entry.includes("flags")));
  show("Excerpt keeps changed paths and a marker for removed values");
  page1.views.show("full");
  const full = drawn(config.rendered);
  assert(full.some((entry) => entry.includes("flags")));
  assert(!full.some((entry) => entry.includes("db:")));
  show("Full includes unchanged values in the new tree");
  page1.views.show("diff");

  // A click replaces only the `<tr>` rows of the container it changes: the rows above it
  // and below its subtree are the same elements, and keyboard focus stays on the toggled
  // branch button.
  const keep = (from) => rowsOf(config.rendered).filter((row) => !from.includes(row));
  let before = rowsOf(config.rendered);
  const flagsBtn = triggerNamed(config.rendered, "flags");
  flagsBtn.focus();
  click(flagsBtn);
  show("a click on a closed unchanged list opens it, as the file view's Values grid does");
  const after = rowsOf(config.rendered);
  assert.equal(after.length, before.length + 2);
  assert.equal(
    after.filter((row) => before.includes(row)).length,
    before.length - 1,
    "only the clicked row is drawn again; every other row is the element it was",
  );
  assert.equal(
    page.activeElement,
    triggerNamed(config.rendered, "flags"),
    "focus stays on the replacement branch toggle button",
  );

  before = rowsOf(config.rendered);
  click(triggerNamed(config.rendered, "services"));
  show("a click on an open modified mapping closes it, previewing its new side");
  assert.ok(
    before.includes(rowsOf(config.rendered).find((row) => rowText(row).startsWith("flags"))),
    "the rows below the closed mapping are the elements they were",
  );
  assert.equal(keep(before).length, 1, "the closed row is the one row drawn again");

  click(triggerNamed(config.rendered, "services"));
  show("opened again, it keeps open what was open inside it");

  // A refusal and a missing renderer both show Source: a refusal is a file that can only
  // show Source and loses its chooser, and a renderer that failed to load keeps it, so
  // choosing Rendered asks again.
  const warnings = [];
  const warn = console.warn;
  console.warn = (...args) => warnings.push(String(args[0]));
  const page2 = await mount(["config/app.yaml"], async () => undefined);
  console.warn = warn;
  steps.push({
    step: "a tree renderer that failed to load leaves the file in Source, its chooser kept",
    files: Object.fromEntries(page2.files.map((file) => [file.name, describe(file)])),
    warnings,
  });
  page2.views.dispose();

  // Disposal takes the grids' listeners with it: a click on a toggle does nothing.
  const tbody = tbodyOf(config.rendered);
  page1.views.dispose();
  const disposedRows = drawn(config.rendered);
  click(triggerNamed(config.rendered, "flags"));
  assert.deepEqual(drawn(config.rendered), disposedRows, "a disposed grid does not redraw");
  steps.push({
    step: "disposal removes each tree's click listener",
    listeners: (tbody.listeners.get("click") ?? []).length,
  });

  checks({
    markdown,
    ROW_BUDGET,
    PAGE,
    diffRows,
    initialExpansion,
    isStructuredProjection,
    mountStructuredDiff,
    renderRowHtml,
  });
  process.stdout.write(
    `${JSON.stringify({ "row budget": ROW_BUDGET, page: PAGE, steps }, null, 2)}\n`,
  );
}

// ── Focused checks ──────────────────────────────────────────────────────────

function checks({
  markdown,
  ROW_BUDGET,
  PAGE,
  diffRows,
  initialExpansion,
  isStructuredProjection,
  mountStructuredDiff,
  renderRowHtml,
}) {
  // As the server answers `name: demo / version: 3 / services: {...}` changed to bump
  // the version, add a port, and drop `db`.
  const projection = {
    version: "structured-diff-v1",
    status: "ready",
    format: "yaml",
    source_only: false,
    root: [
      {
        change: "modified",
        type: "map",
        entries: [
          { key: "name", change: "context", value: "demo" },
          { key: "version", change: "removed", value: 3 },
          { key: "version", change: "added", value: 4 },
          {
            key: "services",
            change: "modified",
            type: "map",
            entries: [
              {
                key: "web",
                change: "modified",
                type: "map",
                entries: [
                  { key: "image", change: "context", value: "nginx" },
                  {
                    key: "ports",
                    change: "modified",
                    type: "list",
                    entries: [
                      { change: "context", value: 80 },
                      { change: "added", value: 443 },
                    ],
                  },
                ],
              },
              { key: "db", change: "removed", value: { image: "postgres", port: 5432 } },
            ],
          },
          { key: "flags", change: "context", value: ["fast", "safe"] },
        ],
      },
    ],
  };

  // What is admitted: a ready tree, with a number's text a string. Not a refusal, which
  // is always this version's, nor a Markdown file's answer.
  assert.ok(isStructuredProjection(projection), "the server's answer is admitted");
  assert.ok(
    !isStructuredProjection({ ...projection, root: [{ change: "modified", type: "map" }] }),
    "a modified entry without entries is not",
  );
  assert.ok(!isStructuredProjection({ ...projection, status: "unsupported" }));
  assert.ok(
    !isStructuredProjection({
      version: "structured-diff-v1",
      status: "too_large",
      root: [],
      source_only: false,
    }),
    "a refusal is not",
  );
  assert.ok(
    !isStructuredProjection({
      version: "markdown-diff-v1",
      status: "ready",
      blocks: [],
      source_only: false,
    }),
    "a Markdown file's answer is not",
  );
  const big = { key: "big", change: "added", value: 1e16, text: "1e+16" };
  assert.ok(isStructuredProjection({ ...projection, root: [big] }));
  assert.ok(
    !isStructuredProjection({ ...projection, root: [{ ...big, text: 1e16 }] }),
    "a number's text is a string",
  );

  // Paths are positions: a removed key and its added successor have their own.
  const open = initialExpansion(projection.root, helpers);
  assert.deepEqual([...open].sort(), ["$", "$/3", "$/3/0", "$/3/0/1", "$/3/1"]);
  const rowLine = (row) =>
    `${"  ".repeat(row.level)}${row.change} ${row.kind} ${row.key ?? (row.isArrayIndex ? "-" : "$")}`;
  const rows = diffRows(projection.root, open, helpers);
  assert.deepEqual(rows.map(rowLine), [
    "modified open $",
    "  context kv name",
    "  removed kv version",
    "  added kv version",
    "  modified open services",
    "    modified open web",
    "      context kv image",
    "      modified open ports",
    "        context item -",
    "        added item -",
    "    removed open db",
    "      removed kv image",
    "      removed kv port",
    "  context open flags",
  ]);
  assert.deepEqual(
    rows.map((row) => row.path),
    [
      "$",
      "$/0",
      "$/1",
      "$/2",
      "$/3",
      "$/3/0",
      "$/3/0/0",
      "$/3/0/1",
      "$/3/0/1/0",
      "$/3/0/1/1",
      "$/3/1",
      "$/3/1/0",
      "$/3/1/1",
      "$/4",
    ],
  );
  assert.equal(rows[4].childCount, 1, "a modified mapping counts the keys its new side holds");
  // Current: the same tree without its removed entries, at the merged tree's paths, so
  // what is open in Diff is open in Current.
  const currentRows = diffRows(projection.root, open, helpers, new Map(), true);
  assert.deepEqual(currentRows.map(rowLine), [
    "modified open $",
    "  context kv name",
    "  added kv version",
    "  modified open services",
    "    modified open web",
    "      context kv image",
    "      modified open ports",
    "        context item -",
    "        added item -",
    "  context open flags",
  ]);
  assert.deepEqual(
    currentRows.map((row) => row.path),
    ["$", "$/0", "$/2", "$/3", "$/3/0", "$/3/0/0", "$/3/0/1", "$/3/0/1/0", "$/3/0/1/1", "$/4"],
  );
  // A page counts what draws: Current draws a full page past a removed entry, and its
  // "more" row counts only the entries Current would draw.
  const paged = [
    {
      change: "modified",
      type: "map",
      entries: [
        { key: "gone", change: "removed", value: 0 },
        ...Array.from({ length: PAGE }, (_, index) => ({
          key: `k${index}`,
          change: "context",
          value: index,
        })),
        { key: "old", change: "removed", value: 1 },
        { key: "new", change: "added", value: 2 },
      ],
    },
  ];
  const pagedMore = (current) => {
    const all = diffRows(paged, new Set(["$"]), helpers, new Map(), current);
    const more = all.at(-1);
    return [all.length, more.kind, more.hidden, more.changed];
  };
  assert.deepEqual(pagedMore(false), [1 + PAGE + 1, "more", 3, 2]);
  assert.deepEqual(pagedMore(true), [1 + PAGE + 1, "more", 1, 1]);
  open.delete("$/3");
  const closed = diffRows(projection.root, open, helpers).find((row) => row.path === "$/3");
  assert.deepEqual(closed.value, { web: { image: "nginx", ports: [80, 443] } });

  // Values grid rows are marked for the change gutter and for screen readers.
  const renderOpts = { tree: helpers, hasFieldCol: true, depthOffset: 1, format: "yaml" };
  const removed = renderRowHtml(rows[2], renderOpts);
  assert.match(removed, /class="diff-structured-row diff-structured-removed"/);
  assert.match(
    removed,
    /<span class="sr-only">Removed: <\/span><span class="structured-node-text tok-key">version<\/span>/,
  );
  const addedItem = renderRowHtml(rows[9], renderOpts);
  assert.match(
    addedItem,
    /Added: <\/span><span class="structured-node-text tok-punct">-<\/span>.*<span class="structured-node-text tok-number">443<\/span>/,
  );
  const modified = renderRowHtml(rows[4], renderOpts);
  assert.match(modified, /class="structured-branch-toggle disclosure-toggle expanded"/);
  assert.match(modified, /\(1 key\)/, "singular count matches structured-node-table.js");
  assert.doesNotMatch(modified, /sr-only/, "a modified container is announced by its rows");
  const { change: _ignored, ...plain } = rows[1];
  assert.equal(renderRowHtml(rows[1], renderOpts), renderRowHtml(plain, renderOpts));
  assert.match(
    renderRowHtml(rows[1], renderOpts),
    /<span class="structured-node-text tok-string">demo<\/span>/,
    "YAML plain strings display without quotes",
  );
  assert.match(
    renderRowHtml(rows[1], { ...renderOpts, format: "json" }),
    /<span class="structured-node-text tok-string">&quot;demo&quot;<\/span>/,
    "JSON strings keep quotes",
  );
  assert.match(
    renderRowHtml({ ...rows[1], value: "true" }, renderOpts),
    /<span class="structured-node-text tok-string">&quot;true&quot;<\/span>/,
    "ambiguous YAML strings stay quoted",
  );

  // D7: a mapping that is an item of a modified list reads `-`; inside a whole value an
  // item keeps its index, as the file view draws it.
  const items = [
    {
      change: "modified",
      type: "list",
      entries: [
        { change: "modified", type: "map", entries: [{ key: "a", change: "added", value: 1 }] },
        { change: "added", value: [{ b: 1 }] },
      ],
    },
  ];
  const itemHost = element("div");
  mountStructuredDiff(itemHost, items, helpers, { format: "yaml" });
  assert.deepEqual(drawn(itemHost), [
    "headers: Index | Value",
    "modified open -: (1 key)",
    "  added leaf a: 1",
    "added open -: (1 item)",
    "  added open 0: (1 key)",
    "    added leaf b: 1",
  ]);

  // A7: a number's JSON text is drawn in place of the value a double keeps.
  const bigRow = diffRows([big], new Set(), helpers)[0];
  assert.match(
    renderRowHtml(bigRow, { tree: helpers, hasFieldCol: true, format: "json" }),
    /<span class="structured-node-text tok-number">1e\+16<\/span>/,
  );
  const wide = { change: "added", key: "id", value: 2 ** 64, text: "18446744073709551616" };
  assert.match(
    renderRowHtml(diffRows([wide], new Set(), helpers)[0], {
      tree: helpers,
      hasFieldCol: true,
      format: "json",
    }),
    />18446744073709551616</,
  );

  // B6: keys and values are text. Every row's markup holds the row's own tags and
  // attributes and nothing a key or value wrote.
  const hostile = '<img src=x onerror="alert(1)">';
  const quoted = `"double" and 'single'`;
  const tricky = [
    {
      change: "modified",
      type: "map",
      entries: [
        { key: hostile, change: "removed", value: quoted },
        { key: hostile, change: "added", value: hostile },
        { key: "__proto__", change: "added", value: { [hostile]: { [quoted]: hostile } } },
        { key: quoted, change: "context", value: { __proto__: null, [hostile]: [quoted] } },
      ],
    },
  ];
  const trickyOpen = initialExpansion(tricky, helpers);
  trickyOpen.add("$/3");
  const markup = diffRows(tricky, trickyOpen, helpers)
    .slice(1)
    .map((row) => renderRowHtml(row, renderOpts));
  const ALLOWED_TAGS = new Set(["tr", "th", "td", "div", "span", "button"]);
  const ATTRIBUTES = new Set([
    "class",
    "data-path",
    "scope",
    "colspan",
    "style",
    "aria-hidden",
    "aria-label",
    "type",
    "aria-expanded",
    "hidden",
  ]);
  for (const html of markup) {
    let rest = html;
    for (const tag of html.matchAll(/<(\/?)([a-z]+)([^>]*)>/g)) {
      assert.ok(ALLOWED_TAGS.has(tag[2]), `a row writes <${tag[2]}>`);
      const attributes = tag[3].replace(/ ([a-z-]+)(?:="[^"<>]*")?/g, (_all, name) => {
        assert.ok(ATTRIBUTES.has(name), `a row writes the attribute ${name}`);
        return "";
      });
      assert.equal(attributes, "", `a row's tag holds ${attributes}`);
      rest = rest.replace(tag[0], "");
    }
    assert.doesNotMatch(rest, /[<>"]/, "a key or value reaches the markup unescaped");
  }
  assert.ok(
    markup.some((html) => rowText(parseRows(html)[0]).includes(hostile)),
    "and a reader sees the text as written",
  );
  // Front matter is set as text: the same content through frontmatterRow writes no markup
  // (the page refuses markup outside a grid) and reads back as written.
  const frontmatter = markdown.frontmatterRow({
    change: "modified",
    entries: [
      { key: hostile, change: "removed", text: quoted },
      { key: "__proto__", change: "added", text: hostile },
      { key: quoted, change: "context", text: hostile },
    ],
  });
  const [details] = frontmatter.children;
  const [, content] = details.children;
  const [table] = content.children;
  const [, body] = table.children;
  assert.equal(body.tagName, "TBODY");
  const cells = body.children
    .filter((row) => !row.hidden)
    .map((row) => {
      assert.equal(row.tagName, "TR");
      assert.deepEqual(
        row.children.map((cell) => cell.tagName),
        ["TH", "TD"],
      );
      return row.children.map((cell) => cell.textContent);
    });
  assert.deepEqual(cells, [
    [`Removed: ${hostile}`, quoted],
    ["Added: __proto__", hostile],
    [quoted, hostile],
  ]);

  // B1 and A14: a long key above many rows is written once, and no path grows with it.
  const longKey = "k".repeat(20_000);
  const longValue = Array.from({ length: 1_000 }, (_, index) => index);
  const long = [
    {
      change: "modified",
      type: "map",
      entries: [{ key: longKey, change: "added", value: longValue }],
    },
  ];
  const longHost = element("div");
  mountStructuredDiff(longHost, long, helpers);
  click(triggerNamed(longHost, longKey));
  const longRows = rowsOf(longHost);
  assert.equal(longRows.length, 1 + PAGE + 1, "the value draws a page and a more row");
  const written = longRows.map((row) => row.getAttribute("data-path") + row.textContent).join("");
  assert.equal(written.split(longKey).length - 1, 1, "the long key is written once");
  assert.ok(
    longRows.every((row) => row.getAttribute("data-path").length <= 10),
    "a path is as long as the tree is deep",
  );

  // A5: a draw is bounded. A whole value's root opens only when the file view would
  // open it; an open container draws a page, and its "more" row the next one.
  const huge = [{ change: "added", value: Array.from({ length: 39_000 }, (_, index) => index) }];
  const hugeHost = element("div");
  mountStructuredDiff(hugeHost, huge, helpers);
  assert.equal(rowsOf(hugeHost).length, 1, "a root past the file view's threshold stays closed");
  click(rowsOf(hugeHost)[0].querySelector(".structured-branch-toggle"));
  assert.equal(rowsOf(hugeHost).length, 1 + PAGE + 1);
  assert.match(drawn(hugeHost).at(-1), new RegExp(`^  added more … More… ${39_000 - PAGE} more$`));
  const firstPage = rowsOf(hugeHost).slice(0, -1);
  click(rowsOf(hugeHost).at(-1).querySelector(".diff-structured-more-btn"));
  assert.equal(rowsOf(hugeHost).length, 1 + 2 * PAGE + 1, "a more row draws the next page");
  assert.ok(
    firstPage.every((row, index) => rowsOf(hugeHost)[index] === row),
    "and replaces only itself",
  );
  click(rowsOf(hugeHost)[0].querySelector(".structured-branch-toggle"));
  assert.equal(rowsOf(hugeHost).length, 1, "closing removes every page");
  click(rowsOf(hugeHost)[0].querySelector(".structured-branch-toggle"));
  assert.equal(rowsOf(hugeHost).length, 1 + 2 * PAGE + 1, "and reopening keeps the pages shown");

  // A mounted grid switches to Current and back, keeping what the reader opened: a removed
  // entry's rows go, and come back where they were.
  const switchHost = element("div");
  const switching = mountStructuredDiff(switchHost, projection.root, helpers, { format: "yaml" });
  const diffDrawn = drawn(switchHost);
  switching.setCurrent(true);
  const currentDrawn = drawn(switchHost);
  assert.equal(diffDrawn.length - currentDrawn.length, 4, "a removed key and a removed mapping");
  assert.ok(
    currentDrawn.every((row) => !row.includes("removed")),
    currentDrawn.join("\n"),
  );
  switching.setCurrent(false);
  assert.deepEqual(drawn(switchHost), diffDrawn);
  const openedHost = element("div");
  const opening = mountStructuredDiff(openedHost, projection.root, helpers, {
    format: "yaml",
    current: true,
  });
  assert.deepEqual(drawn(openedHost), currentDrawn, "a grid can open in Current");
  opening.dispose();
  switching.dispose();

  // An unwrapped root whose only entries were removed renders `{}` / `[]` in Full view
  // rather than an empty header-only tbody.
  const emptiedMap = [
    { change: "modified", type: "map", entries: [{ key: "a", change: "removed", value: 1 }] },
  ];
  const emptiedHost = element("div");
  const emptied = mountStructuredDiff(emptiedHost, emptiedMap, helpers, { format: "json" });
  emptied.setCurrent(true, false);
  assert.deepEqual(
    drawn(emptiedHost),
    ["headers: Field | Value", "modified empty {}"],
    "emptied mapping shows {} in Full",
  );
  emptied.dispose();
  const emptiedList = [
    { change: "modified", type: "list", entries: [{ change: "removed", value: 1 }] },
  ];
  const emptiedListHost = element("div");
  const emptiedListView = mountStructuredDiff(emptiedListHost, emptiedList, helpers, {
    format: "json",
  });
  emptiedListView.setCurrent(true, false);
  assert.deepEqual(
    drawn(emptiedListHost),
    ["headers: Index | Value", "modified empty []"],
    "emptied list shows [] in Full",
  );
  emptiedListView.dispose();

  // Many whole values under one modified mapping: its first page of entries, then the
  // values open in order while the first draw stays within its budget. Clicking More… on
  // an unwrapped root incrementally appends the next page without rebuilding kept rows.
  const many = [
    {
      change: "modified",
      type: "map",
      entries: Array.from({ length: 1_998 }, (_, index) => ({
        key: `k${index}`,
        change: index % 2 ? "added" : "context",
        value: Array.from({ length: 19 }, (_unused, item) => item),
      })),
    },
  ];
  const manyHost = element("div");
  mountStructuredDiff(manyHost, many, helpers);
  const manyRows = drawn(manyHost);
  assert.ok(
    rowsOf(manyHost).length <= ROW_BUDGET,
    `the first draw is ${rowsOf(manyHost).length} rows`,
  );
  assert.match(
    manyRows.at(-1),
    new RegExp(`^modified more … More… ${1_998 - PAGE} more, ${(1_998 - PAGE) / 2} changed$`),
    "a modified mapping's more row counts the changes it holds",
  );
  assert.ok(manyRows.includes("added open k1: (19 items)"), "the first added value opens");
  assert.ok(
    manyRows.some((row) => row.startsWith(`added closed k${PAGE - 1}: [0, 1, 2`)),
    "and a value past the budget stays closed",
  );
  const beforeUnwrappedPage = rowsOf(manyHost).slice(0, -1);
  click(rowsOf(manyHost).at(-1).querySelector(".diff-structured-more-btn"));
  assert.ok(
    beforeUnwrappedPage.every((row, index) => rowsOf(manyHost)[index] === row),
    "paging an unwrapped root keeps every previously drawn row element",
  );

  // Every recorded first draw is within the budget, and the source-only answer notes it.
  for (const answer of Object.values(recording)) {
    if (isStructuredProjection(answer)) {
      const host = element("div");
      mountStructuredDiff(host, answer.root, helpers, {
        format: answer.format,
        sourceOnly: answer.source_only,
      });
      assert.ok(rowsOf(host).length <= ROW_BUDGET);
      assert.equal(host.children[0].tagName === "P", answer.source_only);
    }
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
