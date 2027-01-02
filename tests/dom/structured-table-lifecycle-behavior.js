// Browserless invariant checks for structured/index.js mount lifecycle, navigation sync,
// table-model.js prototype-safe column handling, and list column filter operator hiding.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const structuredUrl = pathToFileURL(
  path.join(repoRoot, "src/metabrowser/builtin_plugins/structured/index.js"),
).href;
const tableModelUrl = pathToFileURL(
  path.join(repoRoot, "src/metabrowser/builtin_plugins/table/table-model.js"),
).href;

function createEl(tag) {
  const attrs = new Map();
  return {
    tagName: String(tag).toUpperCase(),
    className: "",
    dataset: {},
    style: {},
    isConnected: true,
    children: [],
    ownerDocument: null,
    innerHTML: "",
    textContent: "",
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.get(k) ?? null;
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    appendChild(n) {
      this.children.push(n);
      return n;
    },
    replaceChildren(...nodes) {
      this.children = [...nodes];
    },
    addEventListener() {},
  };
}

async function testStructuredLifecycle() {
  const winListeners = new Map();
  const doc = {
    createElement(tag) {
      const el = createEl(tag);
      el.ownerDocument = doc;
      return el;
    },
  };
  globalThis.document = doc;
  globalThis.window = {
    document: doc,
    addEventListener(type, fn) {
      const list = winListeners.get(type) ?? [];
      list.push(fn);
      winListeners.set(type, list);
    },
    removeEventListener(type, fn) {
      const list = winListeners.get(type) ?? [];
      const idx = list.indexOf(fn);
      if (idx !== -1) {
        list.splice(idx, 1);
      }
      winListeners.set(type, list);
    },
    dispatchEvent(evt) {
      for (const fn of [...(winListeners.get(evt.type) ?? [])]) {
        fn(evt);
      }
    },
  };

  const views = new Map();
  let navCurrent = { path: "env.json", query: "" };
  let failTableLoadOnce = true;
  const mountedEvents = [];
  const readerRevisions = [];
  const valuesResolvers = [];

  globalThis.window.metabrowser = {
    perf: { measure: (_name, fn) => fn() },
    icons: { copy: "Copy" },
    ownDelegate() {},
    navigation: {
      current: () => navCurrent,
      open: async (target) => {
        navCurrent = { path: target.path, query: target.query ?? "" };
      },
      href: (target) => `/view/${target.path}${target.query ? `?${target.query}` : ""}`,
    },
    loadStructuredTree: async () => ({
      expansion: {},
      materializeRows: () => [],
      renderRowHtml: () => "",
      formatValue: () => "",
      generateStructuredPreview: () => "",
      calculateOptimalExpansion: () => new Set(),
      renderInlineTree: () => ({ dispose() {} }),
    }),
    plugins: {
      async load(name) {
        assert.equal(name, "table");
        if (failTableLoadOnce) {
          failTableLoadOnce = false;
          throw new Error("transient table load failure");
        }
        return {
          mountTable(host, opts) {
            host.textContent = `TABLE:${opts.table}`;
            mountedEvents.push(["mountTable", opts.table]);
            return {
              ready: Promise.resolve(),
              suspend() {
                mountedEvents.push(["suspendTable", opts.table]);
              },
              resume() {
                mountedEvents.push(["resumeTable", opts.table]);
              },
              dispose() {
                mountedEvents.push(["disposeTable", opts.table]);
              },
            };
          },
        };
      },
    },
    registerView(kind, viewId, spec) {
      views.set(`${kind}:${viewId}`, spec);
    },
    fetchPluginData: async () => ({
      parsed: {},
      yaml_available: true,
      parse_error: null,
      truncated: false,
    }),
    createStructuredPageReader: (_path, opts) => {
      readerRevisions.push(opts?.revision);
      return {
        table: async () => ({}),
        copyRow: async () => "",
        loadMore: async () => ({}),
      };
    },
    mountStructuredNodeTable(host, readPage) {
      return new Promise((resolve) => {
        valuesResolvers.push(() => {
          host.textContent = "VALUES";
          mountedEvents.push(["mountValues"]);
          void readPage();
          resolve({
            ready: Promise.resolve(),
            suspend() {
              mountedEvents.push(["suspendValues"]);
            },
            resume() {
              mountedEvents.push(["resumeValues"]);
            },
            dispose() {
              mountedEvents.push(["disposeValues"]);
            },
          });
        });
      });
    },
  };

  await import(structuredUrl);
  const tableView = views.get("structured:table");
  assert.ok(tableView);

  // 1. Transient plugins.load("table") failure must not poison subsequent renders,
  //    and render() returns a handle synchronously so dispose() cleans listeners.
  navCurrent = { path: "env.json", query: "table=%2Fitems" };
  const container1 = doc.createElement("div");
  const handle1 = await tableView.render(container1, {
    path: "env.json",
    raw: { mtime_hash: "rev-1" },
  });
  await assert.rejects(handle1.ready, /transient table load failure/);
  handle1.dispose();
  assert.equal(
    (winListeners.get("popstate") ?? []).length,
    0,
    "popstate listener cleaned on dispose",
  );
  assert.equal(
    (winListeners.get("metabrowser:navigation-fragment") ?? []).length,
    0,
    "navigation-fragment listener cleaned on dispose",
  );

  // Retry succeeds cleanly now that poisoned promise was cleared.
  const container2 = doc.createElement("div");
  const handle2 = await tableView.render(container2, {
    path: "env.json",
    raw: { mtime_hash: "rev-1" },
  });
  await handle2.ready;
  assert.equal(container2.children.length, 1);
  assert.equal(container2.children[0].textContent, "TABLE:/items");

  // 2. Same-path metabrowser:navigation-fragment switches to another ?table= without popstate.
  navCurrent = { path: "env.json", query: "table=%2Fother" };
  globalThis.window.dispatchEvent({ type: "metabrowser:navigation-fragment" });
  await new Promise(setImmediate);
  assert.equal(container2.children[0].textContent, "TABLE:/other");

  // 3. Rapid Values <-> ?table= race must not let stale mountStructuredNodeTable clobber DOM.
  navCurrent = { path: "env.json", query: "" };
  globalThis.window.dispatchEvent({ type: "metabrowser:navigation-fragment" });
  assert.equal(valuesResolvers.length, 1, "Values mount started");
  // Before Values import settles, navigate immediately to ?table=/fast.
  navCurrent = { path: "env.json", query: "table=%2Ffast" };
  globalThis.window.dispatchEvent({ type: "metabrowser:navigation-fragment" });
  await new Promise(setImmediate);
  assert.equal(container2.children[0].textContent, "TABLE:/fast");
  // Now resolve the stale Values mount: it must dispose itself and leave container2 untouched.
  valuesResolvers.shift()();
  await new Promise(setImmediate);
  assert.equal(container2.children[0].textContent, "TABLE:/fast");
  assert.ok(
    mountedEvents.some(([ev]) => ev === "disposeValues"),
    "stale Values mount must be disposed",
  );

  // 4. Returning from ?table= to Values calls resetReader() so revision is dropped.
  readerRevisions.length = 0;
  navCurrent = { path: "env.json", query: "" };
  globalThis.window.dispatchEvent({ type: "metabrowser:navigation-fragment" });
  assert.equal(valuesResolvers.length, 1);
  valuesResolvers.shift()();
  await new Promise(setImmediate);
  assert.equal(container2.children[0].textContent, "VALUES");
  assert.deepEqual(
    readerRevisions,
    [undefined],
    "returning from ?table= to Values must drop stale initial revision",
  );

  // 5. suspend() -> URL changes while suspended -> resume() must NOT resume stale active view.
  mountedEvents.length = 0;
  handle2.suspend();
  assert.deepEqual(mountedEvents, [["suspendValues"]]);
  navCurrent = { path: "env.json", query: "table=%2Fafter_resume" };
  handle2.resume();
  await new Promise(setImmediate);
  assert.ok(
    !mountedEvents.some(([ev]) => ev === "resumeValues"),
    "resume() must not resume stale view when selectedTable() changed",
  );
  assert.equal(container2.children[0].textContent, "TABLE:/after_resume");

  handle2.dispose();
  assert.equal((winListeners.get("popstate") ?? []).length, 0);
  assert.equal((winListeners.get("metabrowser:navigation-fragment") ?? []).length, 0);
}

async function testPrototypeSafeTableModel() {
  const model = await import(tableModelUrl);
  const cols = ["__proto__", "constructor", "toString", "ok"];
  const fields = cols.map((name) => ({ name, type: "text", sortable: true, filterable: true }));
  const row1Cells = Object.create(null);
  row1Cells[cols[0]] = "proto-val";
  row1Cells.ok = "yes";
  const row2Cells = {};
  row2Cells.ok = "sparse";
  const rows = [
    { key: "@1", cells: row1Cells },
    { key: "@2", cells: row2Cells },
  ];

  // TSV/CSV must treat absent constructor/toString/__proto__ as absent (empty), not native code.
  const tsv = model.rowsTsv(cols, rows, fields);
  assert.ok(!tsv.includes("native code"), `TSV leaked Object.prototype: ${tsv}`);
  assert.ok(!tsv.includes("{}"), `TSV leaked __proto__ prototype object: ${tsv}`);
  assert.equal(tsv, "__proto__\tconstructor\ttoString\tok\nproto-val\t\t\tyes\n\t\t\tsparse\n");

  const csv = model.rowsCsv(cols, rows, fields);
  assert.equal(csv, "__proto__,constructor,toString,ok\nproto-val,,,yes\n,,,sparse\n");

  // JSON export must preserve "__proto__" as an own key and omit absent prototype-named columns.
  const jsonText = model.rowsJson(cols, rows, fields);
  assert.ok(
    jsonText.includes('"__proto__": "proto-val"'),
    `JSON export dropped __proto__: ${jsonText}`,
  );
  assert.ok(!jsonText.includes("native code"));

  // columnWidths & fitColumns must not inherit Function from Object.prototype or produce NaN.
  const measured = model.columnWidths(cols, rows, fields, {});
  for (const name of cols) {
    assert.equal(typeof measured.widths[name], "number", `width for ${name} must be numeric`);
    assert.ok(Number.isFinite(measured.widths[name]));
  }
  const fitted = model.fitColumns({
    columns: cols,
    widths: measured.widths,
    chPx: 8,
    fixedPx: 40,
    padPx: 16,
    available: 1000,
    chosen: false,
  });
  assert.deepEqual(fitted.visible, cols);
}

async function main() {
  await testStructuredLifecycle();
  await testPrototypeSafeTableModel();
  console.log("structured table lifecycle OK");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
