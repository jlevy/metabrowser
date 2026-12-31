// Browserless SoftSchema session: mount the real folder Table view (collection overview,
// single-table auto-open, clean #table catalog URLs, unknown ?table= error, bounded
// mounted-table LRU, Pause-safe live refresh, layered record callbacks) and single-file
// Record & Schema views against realistic collection and describe answers.
const assert = require("node:assert/strict");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

class Element extends FakeElement {
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector) {
    const out = [];
    const match = (node) => {
      if (selector.startsWith(".")) {
        return node.classList.contains(selector.slice(1));
      }
      if (selector.startsWith("[") && selector.endsWith("]")) {
        const inner = selector.slice(1, -1);
        const eq = inner.indexOf("=");
        if (eq < 0) {
          return node.getAttribute(inner) !== null;
        }
        const attr = inner.slice(0, eq);
        const val = inner.slice(eq + 1).replace(/^"|"$/g, "");
        return node.getAttribute(attr) === val;
      }
      return node.localName === selector.toLowerCase();
    };
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) {
          if (match(child)) {
            out.push(child);
          }
          walk(child);
        }
      }
    };
    walk(this);
    return out;
  }
}

async function main() {
  const plugins = "../../src/metabrowser/builtin_plugins";
  const sdk = createSdkSandbox();
  const path = "people";
  /** @type {{path: string, query?: string, fragment?: string}} */
  let current = { path, query: "", fragment: "table" };
  /** @type {Array<{target: {path: string, query?: string, fragment?: string}, options?: unknown}>} */
  const navigations = [];
  let answer = {
    root: "kb",
    state: "indexing",
    phase: "discovering",
    generation: "indexing",
    complete: false,
    paths_checked: 0,
    records_processed: 0,
    files_total: 0,
    cache_available: true,
    tables: [],
    summary: null,
  };
  let folderDescribe = null;
  let recordDescribe = null;
  let schemaDescribe = null;
  const describeCalls = [];

  /** @type {Map<string, (container: Element, ctx: {path?: string}) => {suspend?: () => void, resume?: () => void, dispose: () => void}>} */
  const registered = new Map();
  /** @type {Map<string, Set<Function>>} */
  const winListeners = new Map();
  let poll;
  const mountLog = [];
  const excerptCalls = [];
  const markdownCalls = [];

  const turn = () => new Promise(setImmediate);
  const href = ({ path: p, query = "", fragment = "" }) =>
    `/view/${p}${query ? `?${query}` : ""}${fragment ? `#${fragment}` : ""}`;
  const realTimers = { setTimeout: global.setTimeout, clearTimeout: global.clearTimeout };
  global.document = { createElement: (tag) => new Element(tag) };
  sdk.document = global.document;

  const tableRecords = new Map();
  function makeMockHandle(tableId, options) {
    const rec = {
      tableId,
      options,
      suspended: 0,
      resumed: 0,
      disposed: 0,
      refreshed: [],
    };
    tableRecords.set(tableId, rec);
    mountLog.push(tableId);
    return {
      ready: Promise.resolve(),
      state: () => ({}),
      suspend() {
        rec.suspended += 1;
      },
      resume() {
        rec.resumed += 1;
      },
      dispose() {
        rec.disposed += 1;
      },
      async refresh(opts) {
        rec.refreshed.push(opts);
      },
    };
  }

  global.window = {
    metabrowser: {
      ...sdk.metabrowser,
      registerView(kind, view, definition) {
        registered.set(`${kind}:${view}`, definition.render);
      },
      fetchPluginData: async (_plugin, endpoint, params) => {
        if (endpoint === "collection") {
          return answer;
        }
        if (endpoint === "describe") {
          describeCalls.push(params.path);
          if (params.path === "people/ada.md" || params.path === "people/ada.json") {
            return recordDescribe;
          }
          if (params.path === "_schemas/person.schema.json") {
            return schemaDescribe;
          }
          return folderDescribe;
        }
        throw new Error(`unexpected endpoint ${endpoint}`);
      },
      mountStructuredExcerpt: async (host, options) => {
        const pages = await options.pages();
        const rootPage = await pages.table(
          { document: 0, path: [], offset: 0 },
          new AbortController().signal,
          2,
          16,
        );
        const src = await pages.source(
          { document: 0, path: [], offset: 0 },
          new AbortController().signal,
        );
        const treeVal = await pages.tree(
          { document: 0, path: [], offset: 0 },
          new AbortController().signal,
        );
        const copied = await pages.copyRow(
          { document: 0, path: [], offset: 0 },
          new AbortController().signal,
        );
        let disposed = false;
        excerptCalls.push({
          label: options.label,
          rootPage,
          src,
          treeVal,
          copied,
          get disposed() {
            return disposed;
          },
        });
        host.textContent = `[excerpt:${options.label}]`;
        return {
          dispose() {
            disposed = true;
          },
        };
      },
      navigation: {
        current: () => current,
        href,
        open: async (target, options) => {
          navigations.push({ target, options });
          current = target;
        },
      },
      plugins: {
        load: async (name) => {
          if (name === "table") {
            return {
              mountTable(_host, options) {
                return makeMockHandle(options.table, options);
              },
            };
          }
          if (name === "markdown") {
            return {
              mountRendered(target, ctx, opts) {
                let disposed = false;
                markdownCalls.push({
                  path: ctx.path,
                  content: ctx.raw?.content,
                  includeToc: opts?.includeToc,
                  get disposed() {
                    return disposed;
                  },
                });
                target.textContent = `[kpress:${ctx.raw?.content}]`;
                return {
                  dispose() {
                    disposed = true;
                  },
                };
              },
            };
          }
          if (name === "structured") {
            return {
              renderRecordValue: () => ({ dispose() {} }),
            };
          }
          throw new Error(`unexpected plugin ${name}`);
        },
      },
    },
    addEventListener: (name, fn) => {
      if (!winListeners.has(name)) {
        winListeners.set(name, new Set());
      }
      winListeners.get(name).add(fn);
    },
    removeEventListener: (name, fn) => {
      winListeners.get(name)?.delete(fn);
    },
  };

  function emitWindow(name) {
    for (const fn of [...(winListeners.get(name) ?? [])]) {
      fn();
    }
  }

  const mod = await import(`${plugins}/softschema/index.js`);
  assert.equal(mod.MOUNTED_TABLE_LRU_MAX, 4);
  assert.ok(registered.has("folder:table"));
  assert.ok(registered.has("markdown:record"));
  assert.ok(registered.has("structured:record"));
  assert.ok(registered.has("structured:schema"));

  global.setTimeout = (callback) => {
    poll = callback;
  };
  global.clearTimeout = () => {
    poll = undefined;
  };

  try {
    // 1. Clean #table fragment routes to "table" via preferredView().
    assert.equal(
      sdk.MetabrowserSourceLineAnchors.preferredView({ path, query: "", fragment: "table" }, [
        { id: "overview" },
        { id: "table" },
        { id: "treemap" },
      ]),
      "table",
    );

    const container = new Element("div");
    const view = registered.get("folder:table")(container, { path });
    await turn();
    assert.equal(winListeners.get("popstate")?.size, 1);
    assert.equal(winListeners.get("metabrowser:navigation-fragment")?.size, 1);

    const progress = container.querySelector(".index-progress");
    assert.equal(progress.hidden, true);
    assert.equal(progress.getAttribute("role"), "status");
    const indicator = container.querySelector(".mb-loading-block");
    assert.equal(indicator.hidden, false);
    const cold = indicator.getAttribute("aria-label");

    answer = { ...answer, phase: "discovering", paths_checked: 512 };
    poll();
    await turn();
    assert.equal(progress.hidden, false);
    const discovery = progress.textContent;
    assert.equal(discovery, "512 paths checked");

    answer = { ...answer, phase: "indexing", records_processed: 128, files_total: 577 };
    poll();
    await turn();
    assert.equal(progress.hidden, false);
    const indexingProgress = progress.textContent;
    assert.equal(indexingProgress, "128 of 577 records");

    // 2. Single-table auto-open on clean `#table` URL (1 non-$problems table, no $problems).
    answer = {
      ...answer,
      state: "ready",
      phase: "ready",
      records_processed: 577,
      files_total: 577,
      generation: "1",
      complete: true,
      summary: { problems: [] },
      tables: [
        {
          id: "person/v2",
          label: "Person",
          count: 577,
          state_counts: { valid: 577 },
          schema_path: "_schemas/person.schema.json",
        },
      ],
    };
    folderDescribe = {
      type: "softschema_describe",
      scope: "folder",
      path,
      root: "kb",
      generation: "1",
      state: "ready",
      complete: true,
      cache_available: true,
      ignore_scope: "scoped-default",
      summary: { total_records: 577, states: { valid: 577 }, schemas: 1, problem_count: 0 },
      tables: [
        {
          id: "person/v2",
          label: "Person",
          count: 577,
          schema_path: "_schemas/person.schema.json",
          schema_title: "Person",
          schema_description: "People tracked in the knowledge base.",
          key_fields: ["id"],
          state_counts: { valid: 577 },
          fields: [],
        },
      ],
      problems: [],
    };
    poll();
    await turn();
    assert.equal(progress.hidden, true);
    assert.equal(indicator.hidden, true);
    assert.deepEqual(mountLog, ["person/v2"], "single-table folder auto-opens directly");
    const autoMount = tableRecords.get("person/v2");
    assert.equal(autoMount.options.live, "external");
    assert.equal(
      href(autoMount.options.catalogAddress),
      "/view/people?catalog=1#table",
      "single-table catalogAddress uses catalog=1#table so Back-to-Tables does not bounce",
    );

    // 3. Verify layered Record hooks (`renderJson` via mountStructuredExcerpt + `renderMarkdown` via markdown plugin).
    const jsonHost = new Element("div");
    const jsonHandle = autoMount.options.renderJson(
      jsonHost,
      [
        { id: "a", score: 1 },
        { id: "b", score: 2 },
      ],
      { field: { name: "entries", title: "Entries" }, record: { source_path: "people/ada.md" } },
    );
    await turn();
    assert.equal(excerptCalls.length, 1);
    assert.equal(excerptCalls[0].label, "Entries");
    assert.deepEqual(excerptCalls[0].rootPage.node.record_table_columns, ["id", "score"]);
    jsonHandle.dispose();
    assert.equal(excerptCalls[0].disposed, true);

    const mdHost = new Element("div");
    const mdHandle = autoMount.options.renderMarkdown(mdHost, "# Heading\n\nProse.", {
      record: { source_path: "people/ada.md" },
    });
    await turn();
    assert.equal(markdownCalls.length, 1);
    assert.equal(markdownCalls[0].path, "people/ada.md");
    assert.equal(markdownCalls[0].includeToc, "off");
    mdHandle.dispose();
    assert.equal(markdownCalls[0].disposed, true);

    // 4. Clicking `← Tables` (`?catalog=1#table`) suspends active table (does NOT dispose) and renders Collection Overview.
    current = autoMount.options.catalogAddress;
    emitWindow("metabrowser:navigation-fragment");
    await turn();
    assert.equal(autoMount.suspended, 1, "leaving table suspends instead of disposing");
    assert.equal(autoMount.disposed, 0);
    const singleOverview = container.querySelector(".softschema-overview");
    assert.ok(singleOverview);
    assert.equal(
      singleOverview.querySelectorAll(".softschema-state-pills").length,
      0,
      "100%-valid table renders zero state pills",
    );
    assert.match(singleOverview.textContent, /Scoped ignore/);
    assert.match(singleOverview.textContent, /People tracked in the knowledge base\./);
    const schemaLink = singleOverview.querySelector(".softschema-schema-link");
    assert.equal(schemaLink.getAttribute("href"), "/view/_schemas/person.schema.json");

    // 5. Returning to `person/v2` at the same generation hits LRU cache (0 remounts, calls resume()).
    current = { path, query: "table=person%2Fv2" };
    emitWindow("popstate");
    await turn();
    assert.equal(mountLog.length, 1, "LRU hit avoids remounting table");
    assert.equal(autoMount.resumed, 1);
    assert.equal(
      autoMount.refreshed.length,
      0,
      "matching generation performs zero refreshes on resume",
    );

    // 6. Generation advance delivers Pause-safe `{ generation, live: true }` to active table.
    answer = { ...answer, generation: "2" };
    poll();
    await turn();
    assert.deepEqual(autoMount.refreshed, [{ generation: "2", live: true }]);

    // 7. Unknown `?table=` renders accessible role="alert" notice with View tables link.
    current = { path, query: "table=missing-table" };
    emitWindow("popstate");
    await turn();
    const missingAlert = container.querySelector(".softschema-missing-table");
    assert.ok(missingAlert);
    const alertBox = missingAlert.querySelector('[role="alert"]');
    assert.equal(alertBox.dataset.severity, "error");
    assert.match(alertBox.textContent, /missing-table/);
    const backToTables = missingAlert.querySelector("a");
    assert.equal(backToTables.getAttribute("href"), "/view/people?catalog=1#table");

    // 8. Multi-table collection with problems: Collection Overview places Contract Tables BEFORE Problems,
    // shows non-zero state pills only on non-valid tables, and clean `#table` catalog fragment.
    answer = {
      ...answer,
      generation: "3",
      complete: true,
      summary: { problems: [{ code: "invalid" }] },
      tables: [
        {
          id: "person/v2",
          label: "Person",
          count: 577,
          state_counts: { valid: 575, repaired: 2 },
          schema_path: "_schemas/person.schema.json",
        },
        {
          id: "org/v1",
          label: "Organization",
          count: 12,
          state_counts: { valid: 12 },
          schema_path: "_schemas/org.schema.json",
        },
        { id: "term/v1", label: "Term", count: 20, state_counts: { valid: 19, unbound: 1 } },
        { id: "note/v1", label: "Note", count: 8, state_counts: { valid: 8 } },
        { id: "task/v1", label: "Task", count: 5, state_counts: { valid: 5 } },
        { id: "$problems", label: "Problems", count: 1 },
      ],
    };
    folderDescribe = {
      type: "softschema_describe",
      scope: "folder",
      path,
      root: "kb",
      generation: "3",
      state: "ready",
      complete: true,
      cache_available: true,
      ignore_scope: "default",
      summary: {
        total_records: 622,
        states: { valid: 619, repaired: 2, unbound: 1 },
        schemas: 2,
        problem_count: 1,
      },
      tables: [
        {
          id: "person/v2",
          label: "Person",
          count: 577,
          schema_path: "_schemas/person.schema.json",
          schema_description: "People",
          state_counts: { valid: 575, repaired: 2 },
        },
        {
          id: "org/v1",
          label: "Organization",
          count: 12,
          schema_path: "_schemas/org.schema.json",
          schema_description: "Orgs",
          state_counts: { valid: 12 },
        },
        { id: "term/v1", label: "Term", count: 20, state_counts: { valid: 19, unbound: 1 } },
        { id: "note/v1", label: "Note", count: 8, state_counts: { valid: 8 } },
        { id: "task/v1", label: "Task", count: 5, state_counts: { valid: 5 } },
      ],
      problems: [
        {
          path: "people/broken.yaml",
          source_path: "people/broken.yaml",
          state: "invalid",
          codes: ["invalid"],
          message: "invalid",
        },
      ],
    };
    current = { path, query: "", fragment: "table" };
    poll();
    await turn();
    const multiOverview = container.querySelector(".softschema-overview");
    assert.ok(multiOverview);
    const sections = multiOverview.querySelectorAll(".softschema-section");
    assert.equal(sections.length, 2);
    assert.match(sections[0].textContent, /^Tables/);
    assert.match(sections[1].textContent, /^Problems \(1\)/);
    const multiText = multiOverview.textContent;
    assert.ok(multiText.includes("2 repaired"), "non-zero repaired pill rendered");
    assert.ok(multiText.includes("1 unbound"), "non-zero unbound pill rendered");
    assert.ok(!multiText.includes("12 valid"), "100%-valid table omits valid pill");

    // Returning to suspended `person/v2` after generation advanced (1/2 -> 3) refreshes stale LRU entry.
    current = { path, query: "table=person%2Fv2" };
    emitWindow("popstate");
    await turn();
    assert.deepEqual(autoMount.refreshed.at(-1), { generation: "3", live: true });

    // 9. Bounded LRU eviction (MOUNTED_TABLE_LRU_MAX = 4): mounting 4 more tables evicts oldest (`person/v2`).
    for (const nextId of ["org/v1", "term/v1", "note/v1", "task/v1"]) {
      current = { path, query: new URLSearchParams({ table: nextId }).toString() };
      emitWindow("popstate");
      await turn();
    }
    assert.equal(autoMount.disposed, 1, "5th distinct table evicts and disposes oldest LRU entry");
    assert.equal(tableRecords.get("org/v1").disposed, 0);
    const multiCatalogHref = href(tableRecords.get("org/v1").options.catalogAddress);
    assert.equal(
      multiCatalogHref,
      "/view/people#table",
      "multi-table catalogAddress uses clean #table fragment",
    );

    // 10. View suspend/resume detaches & reattaches listeners, disposes inactive LRU entries,
    // and suspends/resumes active table.
    const activeTask = tableRecords.get("task/v1");
    const inactiveOrg = tableRecords.get("org/v1");
    view.suspend();
    assert.equal(winListeners.get("popstate")?.size, 0);
    assert.equal(winListeners.get("metabrowser:navigation-fragment")?.size, 0);
    assert.equal(activeTask.suspended, 1);
    assert.equal(inactiveOrg.disposed, 1, "suspend disposes inactive detached table LRU entries");
    view.resume();
    await turn();
    assert.equal(winListeners.get("popstate")?.size, 1);
    assert.equal(winListeners.get("metabrowser:navigation-fragment")?.size, 1);
    assert.equal(activeTask.resumed, 1);

    // 10b. Dynamic catalogAddress transitions cleanly when multi-table becomes single-table.
    answer = {
      ...answer,
      generation: "3b",
      tables: [{ id: "task/v1", label: "Task", count: 2 }],
    };
    poll();
    await turn();
    assert.equal(
      href(activeTask.options.catalogAddress),
      "/view/people?catalog=1#table",
      "catalogAddress switches dynamically to ?catalog=1#table once only one contract remains",
    );

    // 10c. Overview re-renders when state transitions indexing -> ready at unchanged generation,
    // and uses `.mb-refreshing` rather than visible loading prose.
    answer = {
      ...answer,
      state: "indexing",
      generation: "same-gen",
      tables: [
        { id: "org/v1", label: "Org", count: 3 },
        { id: "task/v1", label: "Task", count: 2 },
      ],
    };
    current = { path, query: "catalog=1", fragment: "table" };
    emitWindow("popstate");
    poll();
    await turn();
    const indexingStats = container.querySelector(".softschema-overview-stats");
    assert.ok(indexingStats?.classList.contains("mb-refreshing"));
    assert.ok(!container.textContent.includes("Refreshing"));
    answer = { ...answer, state: "ready" };
    poll();
    await turn();
    const settledStats = container.querySelector(".softschema-overview-stats");
    assert.ok(!settledStats?.classList.contains("mb-refreshing"));

    // 10d. Provisional indexing suppresses unknown-table alert and empty-folder flash.
    answer = {
      ...answer,
      state: "indexing",
      complete: false,
      tables: [{ id: "org/v1", label: "Org", count: 1 }],
    };
    current = { path, query: "table=slow-item%2Fv1" };
    emitWindow("popstate");
    poll();
    await turn();
    assert.equal(container.querySelector('[role="alert"]'), null);

    // Return to activeTask before step 11.
    answer = {
      ...answer,
      state: "ready",
      complete: true,
      generation: "3c",
      tables: [{ id: "task/v1", label: "Task", count: 2 }],
    };
    current = { path, query: "table=task%2Fv1" };
    emitWindow("popstate");
    poll();
    await turn();
    const reattachedTask = tableRecords.get("task/v1");

    // 11. Removed table is evicted & disposed before refresh.
    const refreshedBeforeRemove = reattachedTask.refreshed.length;
    answer = { ...answer, generation: "4", tables: [] };
    poll();
    await turn();
    assert.equal(reattachedTask.disposed, 1, "removed table is disposed on generation change");
    assert.equal(reattachedTask.refreshed.length, refreshedBeforeRemove);

    // 12. Coverage warnings & complete-with-invalid status clearing.
    const status = container.querySelector(".table-status");
    answer = {
      ...answer,
      complete: false,
      state: "ready",
      generation: "partial",
      summary: {
        problems: [
          { code: "total_byte_limit" },
          { code: "directory_unreadable" },
          { code: "file_unreadable" },
          { code: "invalid" },
        ],
      },
    };
    current = { path, query: "", fragment: "table" };
    poll();
    await turn();
    assert.equal(status.hidden, false);
    assert.equal(status.dataset.severity, "warning");
    const partial = status.textContent;

    answer = {
      ...answer,
      generation: "bounded",
      summary: { problems: [{ code: "entry_limit" }, { code: "file_too_large" }] },
    };
    poll();
    await turn();
    const bounded = status.textContent;

    answer = {
      ...answer,
      complete: true,
      generation: "complete",
      tables: [{ id: "person/v2", label: "Person", count: 1 }],
      summary: { problems: [{ code: "invalid" }] },
    };
    poll();
    await turn();
    assert.equal(status.hidden, true, "complete discovery can still report invalid records");

    // 13. View dispose() cleans up ALL cached LRU entries and window listeners.
    view.dispose();
    assert.equal(winListeners.get("popstate")?.size, 0);
    assert.equal(winListeners.get("metabrowser:navigation-fragment")?.size, 0);
    for (const rec of tableRecords.values()) {
      assert.ok(rec.disposed >= 1, `table ${rec.tableId} disposed on view teardown`);
    }

    // 14. Single-file Record view (`markdown:record` & `structured:record`).
    recordDescribe = {
      type: "softschema_describe",
      scope: "record",
      path: "people/ada.md",
      folder_path: "people",
      contract: "example:Person/v1",
      table_id: "example:Person/v1",
      table_label: "Person",
      record_key: "r.ada",
      state: "repaired",
      schema_path: "_schemas/person.schema.json",
      errors: [],
      repairs: [{ field: "score", reason: "Coerced string to number" }],
      envelope: "frontmatter",
      has_body: true,
      table_query: "table=example%3APerson%2Fv1&record=r.ada",
    };
    const recordHost = new Element("div");
    const recView = registered.get("markdown:record")(recordHost, { path: "people/ada.md" });
    await turn();
    const openTableLink = recordHost.querySelector(".softschema-open-table");
    assert.ok(openTableLink, "Record view renders Open in table control");
    assert.equal(openTableLink.textContent, "Open in table");
    assert.equal(
      openTableLink.getAttribute("href"),
      "/view/people?table=example%3APerson%2Fv1&record=r.ada",
    );
    openTableLink.listeners.get("click")({ button: 0, preventDefault() {} });
    await turn();
    assert.deepEqual(navigations.at(-1), {
      target: { path: "people", query: "table=example%3APerson%2Fv1&record=r.ada" },
      options: { viewId: "table" },
    });
    assert.match(recordHost.textContent, /Coerced string to number/);
    recView.dispose();

    // 15. Single-file Schema view (`structured:schema`).
    schemaDescribe = {
      type: "softschema_describe",
      scope: "schema",
      path: "_schemas/person.schema.json",
      contract: "example:Person/v1",
      schema_id: "https://example.invalid/person.schema.json",
      title: "Person",
      description: "Compiled person contract.",
      softmeta: {},
      defs: ["Role"],
      required_count: 1,
      field_count: 2,
      fields: [
        {
          name: "name",
          type: "text",
          list: false,
          required: true,
          nullable: false,
          title: "Full Name",
          description: "Display name.",
          enum: null,
          format: null,
          pattern: null,
        },
        {
          name: "tags",
          type: "text",
          list: true,
          required: false,
          nullable: false,
          title: null,
          description: "Category tags.",
          item_enum: ["core", "ext"],
          item_pattern: "^[a-z]+$",
          format: null,
          pattern: null,
        },
      ],
    };
    const schemaHost = new Element("div");
    const schemaView = registered.get("structured:schema")(schemaHost, {
      path: "_schemas/person.schema.json",
    });
    await turn();
    const fieldsTable = schemaHost.querySelector(".softschema-fields-table");
    assert.ok(fieldsTable, "Schema view renders resolved fields table");
    assert.match(schemaHost.textContent, /2 fields · 1 required · 1 definition/);
    assert.match(schemaHost.textContent, /Role/);
    assert.match(fieldsTable.textContent, /text\[\]/);
    assert.match(fieldsTable.textContent, /enum: core, ext/);
    assert.match(fieldsTable.textContent, /\^\[a-z\]\+\$/);
    schemaView.dispose();

    console.log(
      JSON.stringify(
        {
          "cold index": cold,
          "collection discovery": discovery,
          "collection indexing": indexingProgress,
          "single-table auto-open": {
            table: autoMount.tableId,
            live: autoMount.options.live,
            catalog: href(autoMount.options.catalogAddress),
          },
          "multi-table catalog": {
            href: multiCatalogHref,
            sections: ["Tables", "Problems (1)"],
          },
          "unknown table alert": alertBox.textContent,
          "lru eviction": {
            max: mod.MOUNTED_TABLE_LRU_MAX,
            evictedOldest: autoMount.disposed === 1,
          },
          "partial index": partial,
          "bounded scan": bounded,
          "record file view": {
            action: openTableLink.textContent,
            href: openTableLink.getAttribute("href"),
          },
          "schema file view": {
            title: schemaDescribe.title,
            stats: "2 fields · 1 required · 1 definition",
          },
        },
        null,
        2,
      ),
    );
  } finally {
    Object.assign(global, realTimers);
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
