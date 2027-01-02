// Browserless DOM session verifying root-array `.structured-subtable` rendering in
// `structured-node-table.js` and `openRecordTable` / `recordTableHref` forwarding
// through `structured-excerpt.js`, including SoftSchema's in-memory structured page
// reader (`createMemoryStructuredPages`), toggle / paging / cancellation / Copy / Tree /
// Source parity, and non-qualifying roots.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

const repoRoot = process.argv[2] ? path.resolve(process.argv[2]) : path.resolve(__dirname, "../..");
const importSrc = (rel) => import(pathToFileURL(path.join(repoRoot, "src/metabrowser", rel)).href);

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

function descendants(node, matches) {
  return node.childNodes.flatMap((child) => [
    ...(matches(child) ? [child] : []),
    ...descendants(child, matches),
  ]);
}

function findTab(host, label) {
  const tab = descendants(
    host,
    (item) => item.getAttribute?.("role") === "tab" && item.textContent === label,
  )[0];
  assert.ok(tab, `missing tab ${label}`);
  return tab;
}

function visiblePanel(host) {
  return descendants(host, (item) => item.getAttribute?.("role") === "tabpanel" && !item.hidden)[0];
}

const turn = () => new Promise(setImmediate);

async function main() {
  const { mountNodeTable } = await importSrc("static/structured-node-table.js");
  const { mountStructuredExcerpt } = await importSrc("static/structured-excerpt.js");

  const copied = [];
  const view = createSdkSandbox({ setTimeout: () => 0 });
  view.navigator = {
    clipboard: {
      async writeText(text) {
        copied.push(text);
      },
    },
  };
  const doc = {
    defaultView: view,
    createElement: (tag) => new Element(tag),
    createComment: () => new Element("#comment"),
    activeElement: null,
  };
  global.document = doc;
  global.window = {
    metabrowser: {
      ...view.metabrowser,
      registerView() {},
      navigation: {
        current: () => null,
        href: ({ path: p, query = "" }) => `/view/${p}${query ? `?${query}` : ""}`,
        open: async () => {},
      },
      plugins: { load: async () => ({}) },
    },
    addEventListener() {},
    removeEventListener() {},
  };

  const { createMemoryStructuredPages } = await importSrc("builtin_plugins/softschema/index.js");

  function makeMb(overrides = {}) {
    /** @type {Array<{value: unknown}>} */
    const treeRenders = [];
    /** @type {Array<{content: string, ext: string}>} */
    const sourceRenders = [];
    return {
      treeRenders,
      sourceRenders,
      mb: {
        ...view.metabrowser,
        navigation: { open: async () => {} },
        mountStructuredNodeTable: async (...args) => mountNodeTable(...args),
        async loadStructuredTree() {
          return {
            renderInlineTree(el, value) {
              treeRenders.push({ value });
              el.textContent = `tree:${JSON.stringify(value)}`;
              return { dispose() {} };
            },
          };
        },
        renderSourceView(el, { content, ext }) {
          sourceRenders.push({ content, ext });
          el.textContent = content;
        },
        ...overrides,
      },
    };
  }

  // 1. SoftSchema-style root array of objects (7 rows) via mountStructuredExcerpt:
  //    renders `.structured-subtable`, forwards `openRecordTable` + `recordTableHref`,
  //    handles plain vs modified click, and preserves Show items / Compact table / Copy / Tree / Source.
  {
    const listings = Array.from({ length: 7 }, (_, i) => ({
      id: `L-${i + 1}`,
      symbol: `SYM${i + 1}`,
      price: (i + 1) * 10,
      ...(i % 2 === 0 ? { exchange: "NYSE" } : {}),
    }));
    const opened = [];
    const { mb, treeRenders, sourceRenders } = makeMb();
    const host = doc.createElement("div");
    const handle = mountStructuredExcerpt(host, mb, {
      label: "Listings",
      ext: ".json",
      path: "companies/acme.md",
      initialExpansion: "embedded",
      pages: async () => createMemoryStructuredPages(listings),
      openRecordTable: (pointer) => opened.push(pointer),
      recordTableHref: (pointer) =>
        pointer
          ? `/view/companies/acme.md?table=${encodeURIComponent(pointer)}`
          : "/view/companies/acme.md",
    });
    await turn();
    await turn();

    const subtables = descendants(host, (el) => el.classList?.contains("structured-subtable"));
    assert.equal(subtables.length, 1, "root array of objects renders .structured-subtable");
    assert.equal(
      descendants(host, (el) => el.classList?.contains("structured-node-grid")).length,
      0,
      "compact root subtable omits outer Index/Value .structured-node-grid",
    );

    const headers = descendants(subtables[0], (el) => el.localName === "th").map(
      (th) => th.textContent,
    );
    assert.deepEqual(headers, ["id", "symbol", "price", "exchange"]);
    const bodyRows = subtables[0].lastChild.childNodes;
    assert.equal(bodyRows.length, 5, "root subtable caps preview at 5 rows");
    assert.equal(bodyRows[0].childNodes[0].textContent, '"L-1"');
    assert.equal(bodyRows[0].childNodes[3].textContent, '"NYSE"');
    assert.equal(bodyRows[1].childNodes[3].textContent, "—", "absent field renders em-dash");
    assert.ok(host.textContent.includes("Showing 5 of 7 rows"));

    // Forwarded Open as table link: plain click activates callback, modified click passes through.
    const openLink = descendants(host, (el) =>
      el.classList?.contains("structured-open-table-link"),
    )[0];
    assert.ok(openLink, "openRecordTable + recordTableHref renders Open as table link");
    assert.equal(openLink.textContent, "Open as table");
    assert.equal(openLink.href, "/view/companies/acme.md");
    let prevented = false;
    openLink.listeners.get("click")({
      button: 0,
      metaKey: true,
      preventDefault() {
        prevented = true;
      },
    });
    assert.equal(prevented, false, "modified click keeps native link navigation");
    assert.deepEqual(opened, []);
    openLink.listeners.get("click")({
      button: 0,
      preventDefault() {
        prevented = true;
      },
    });
    assert.equal(prevented, true, "plain click prevents default");
    assert.deepEqual(opened, [""]);

    // Tree and Source tabs see the root array.
    findTab(host, "Tree").listeners.get("click")();
    await turn();
    assert.deepEqual(treeRenders.at(-1).value, listings);
    findTab(host, "Source").listeners.get("click")();
    await turn();
    assert.equal(sourceRenders.at(-1).ext, ".json");
    assert.deepEqual(JSON.parse(sourceRenders.at(-1).content), listings);
    findTab(host, "Values").listeners.get("click")();
    await turn();

    // Toggle Show items -> renders full .structured-node-grid with Compact table, Open as table, Copy, and item selection.
    const showItems = descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0];
    assert.ok(showItems);
    showItems.focus();
    showItems.listeners.get("click")();
    assert.equal(
      descendants(host, (el) => el.classList?.contains("structured-subtable")).length,
      0,
    );
    assert.equal(
      descendants(host, (el) => el.classList?.contains("structured-node-grid")).length,
      1,
    );
    const compactBtn = descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Compact table",
    )[0];
    assert.ok(compactBtn);
    assert.equal(doc.activeElement, compactBtn, "Show items moves focus to Compact table");
    assert.ok(
      descendants(host, (el) => el.classList?.contains("structured-open-table-link")).length === 1,
      "Open as table remains accessible in Show items mode",
    );

    // Inline copy works in Show items mode.
    const copy0 = descendants(host, (el) => el.getAttribute?.("aria-label") === "Copy 0")[0];
    assert.ok(copy0);
    copy0.listeners.get("click")();
    await turn();
    assert.deepEqual(JSON.parse(copied.at(-1)), listings[0]);

    // Selecting an item updates selection for Source/Tree; returning to Compact table restores root selection.
    const item0Toggle = descendants(host, (el) =>
      el.classList?.contains("structured-branch-toggle"),
    )[0];
    assert.ok(item0Toggle);
    item0Toggle.listeners.get("click")();
    findTab(host, "Tree").listeners.get("click")();
    await turn();
    assert.deepEqual(treeRenders.at(-1).value, listings[0]);
    findTab(host, "Values").listeners.get("click")();
    await turn();

    compactBtn.focus();
    compactBtn.listeners.get("click")();
    const restoredShowItems = descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0];
    assert.equal(
      doc.activeElement,
      restoredShowItems,
      "Compact table restores focus to Show items",
    );
    assert.equal(
      descendants(host, (el) => el.classList?.contains("structured-subtable")).length,
      1,
    );
    findTab(host, "Tree").listeners.get("click")();
    await turn();
    assert.deepEqual(
      treeRenders.at(-1).value,
      listings,
      "Compact table resets excerpt selection back to root array",
    );
    handle.dispose();
  }

  // 2. openRecordTable without recordTableHref renders a button; omitting openRecordTable omits the control.
  {
    const opened = [];
    const { mb } = makeMb();
    const hostBtn = doc.createElement("div");
    const handleBtn = mountStructuredExcerpt(hostBtn, mb, {
      label: "Filings",
      ext: ".json",
      path: "filings.json",
      pages: async () => createMemoryStructuredPages([{ form: "10-K", year: 2026 }]),
      openRecordTable: (pointer) => opened.push(pointer),
    });
    await turn();
    await turn();
    const btn = descendants(hostBtn, (el) =>
      el.classList?.contains("structured-open-table-btn"),
    )[0];
    assert.ok(btn, "openRecordTable without recordTableHref renders button control");
    assert.equal(btn.textContent, "Open as table");
    assert.ok(hostBtn.textContent.includes("1 row"));
    assert.ok(!hostBtn.textContent.includes("1 rows"));
    btn.listeners.get("click")();
    assert.deepEqual(opened, [""]);
    handleBtn.dispose();

    const hostPlain = doc.createElement("div");
    const handlePlain = mountStructuredExcerpt(hostPlain, mb, {
      label: "Bars",
      ext: ".json",
      path: "bars.json",
      pages: async () =>
        createMemoryStructuredPages([
          { t: 1, close: 100 },
          { t: 2, close: 101 },
        ]),
    });
    await turn();
    await turn();
    assert.equal(
      descendants(hostPlain, (el) => el.classList?.contains("structured-subtable")).length,
      1,
    );
    assert.equal(
      descendants(
        hostPlain,
        (el) =>
          el.classList?.contains("structured-open-table-btn") ||
          el.classList?.contains("structured-open-table-link"),
      ).length,
      0,
      "without openRecordTable no Open as table control is rendered",
    );
    assert.ok(hostPlain.textContent.includes("2 rows"));
    handlePlain.dispose();
  }

  // 3. page.record_table === true without mountRecords (and without node.record_table_columns)
  //    infers leading columns (capped at 5) and renders `.structured-subtable`;
  //    when mountRecords IS supplied (standalone file), mountRecords still owns the view.
  {
    const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
    const recordPage = {
      status: "ready",
      format: "yaml",
      document_count: 1,
      record_table: true,
      node: { kind: "array", child_count: 2 },
      children: [
        {
          segment: 0,
          node: {
            kind: "object",
            child_count: 6,
            children: [
              { segment: "c1", node: scalar("a") },
              { segment: "c2", node: scalar("b") },
              { segment: "c3", node: scalar("c") },
              { segment: "c4", node: scalar("d") },
              { segment: "c5", node: scalar("e") },
              { segment: "c6", node: scalar("f") },
            ],
          },
        },
        {
          segment: 1,
          node: {
            kind: "object",
            child_count: 2,
            children: [
              { segment: "c1", node: scalar("x") },
              { segment: "c2", node: scalar("y") },
            ],
          },
        },
      ],
      next_offset: null,
    };

    const opened = [];
    const hostExcerpt = doc.createElement("div");
    const mountedExcerpt = mountNodeTable(hostExcerpt, async () => recordPage, {
      openRecordTable: (pointer) => opened.push(pointer),
    });
    await mountedExcerpt.ready;
    const sub = descendants(hostExcerpt, (el) => el.classList?.contains("structured-subtable"))[0];
    assert.ok(sub, "page.record_table without mountRecords renders .structured-subtable");
    const cols = descendants(sub, (el) => el.localName === "th").map((th) => th.textContent);
    assert.deepEqual(cols, ["c1", "c2", "c3", "c4", "c5"], "inferred columns cap at 5");
    descendants(hostExcerpt, (el) =>
      el.classList?.contains("structured-open-table-btn"),
    )[0].listeners.get("click")();
    assert.deepEqual(opened, [""]);
    mountedExcerpt.dispose();

    let recordsMounted = 0;
    const hostStandalone = doc.createElement("div");
    const mountedStandalone = mountNodeTable(hostStandalone, async () => recordPage, {
      async mountRecords(container) {
        recordsMounted += 1;
        container.textContent = "standalone-grid";
        return { dispose() {} };
      },
    });
    await mountedStandalone.ready;
    assert.equal(recordsMounted, 1, "standalone mountRecords still takes precedence");
    assert.equal(
      descendants(hostStandalone, (el) => el.classList?.contains("structured-subtable")).length,
      0,
    );
    mountedStandalone.dispose();
  }

  // 4. Root pagination (20 items) preserves loaded pages across Compact table <-> Show items
  //    and aborts an in-flight More… continuation if the user switches back to Compact table.
  {
    const rows = Array.from({ length: 20 }, (_, i) => ({ id: i, name: `Row ${i}` }));
    const rawPages = createMemoryStructuredPages(rows);
    let readCount = 0;
    let holdNext = false;
    let releaseHeld;
    let heldSignal;
    const host = doc.createElement("div");
    const mounted = mountNodeTable(host, async (pos, signal, depth, limit) => {
      readCount += 1;
      if (holdNext && pos.offset > 0) {
        heldSignal = signal;
        return new Promise((resolve) => {
          releaseHeld = () => resolve(rawPages.table(pos, signal, depth, limit));
        });
      }
      return rawPages.table(pos, signal, depth, limit);
    });
    await mounted.ready;
    assert.equal(readCount, 1);
    assert.ok(host.textContent.includes("Showing 5 of 20 rows"));

    // Enter Show items, trigger More… while held, then cancel via Compact table.
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    holdNext = true;
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "More…",
    )[0].listeners.get("click")();
    await turn();
    assert.equal(readCount, 2);
    assert.equal(heldSignal.aborted, false);
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Compact table",
    )[0].listeners.get("click")();
    assert.equal(heldSignal.aborted, true, "switching to Compact table aborts in-flight More…");
    releaseHeld();
    await turn();

    // Re-enter Show items, complete More…, toggle back and forth: all 20 cached rows persist with no extra read.
    holdNext = false;
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "More…",
    )[0].listeners.get("click")();
    await turn();
    assert.equal(readCount, 3);
    const rootItemIndices = () =>
      descendants(host, (el) => el.localName === "th" && el.scope === "row")
        .map((th) => th.firstChild?.textContent?.replace("Copy index", "").trim() ?? "")
        .filter((key) => /^\d+$/.test(key))
        .map(Number);
    const expectedIndices = Array.from({ length: 20 }, (_, i) => i);
    assert.deepEqual(rootItemIndices(), expectedIndices);
    const tbodyRows = descendants(host, (el) => el.localName === "tbody")[0].childNodes;
    const compactRowIdx = tbodyRows.findIndex((tr) => tr.textContent?.includes("Compact table"));
    assert.equal(compactRowIdx, 0, "Compact table control stays at top of tbody above item 0");
    assert.equal(
      descendants(host, (el) => el.localName === "button" && el.textContent === "More…").length,
      0,
    );

    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Compact table",
    )[0].listeners.get("click")();
    assert.equal(
      descendants(host, (el) => el.classList?.contains("structured-subtable")).length,
      1,
    );
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    assert.deepEqual(
      rootItemIndices(),
      expectedIndices,
      "cached continuation rows survive toggling modes",
    );
    assert.equal(readCount, 3, "re-entering Show items issues zero extra fetches");
    mounted.dispose();
  }

  // 5. Trimmed wide root rows render "…" (Field not loaded) rather than fabricated "—".
  {
    const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
    const host = doc.createElement("div");
    const mounted = mountNodeTable(host, async () => ({
      status: "ready",
      format: "json",
      document_count: 1,
      node: {
        kind: "array",
        child_count: 2,
        record_table_pointer: "",
        record_table_columns: ["a", "b", "c"],
      },
      children: [
        {
          segment: 0,
          node: {
            kind: "object",
            child_count: 3,
            children: [
              { segment: "a", node: scalar("1", "number") },
              { segment: "b", node: scalar("ok") },
            ],
          },
        },
        {
          segment: 1,
          node: {
            kind: "object",
            child_count: 2,
            children: [
              { segment: "a", node: scalar("2", "number") },
              { segment: "b", node: scalar("done") },
            ],
          },
        },
      ],
      next_offset: null,
    }));
    await mounted.ready;
    const sub = descendants(host, (el) => el.classList?.contains("structured-subtable"))[0];
    assert.ok(sub);
    const bodyRows = sub.lastChild.childNodes;
    assert.equal(bodyRows[0].childNodes[2].textContent, "…");
    assert.equal(
      bodyRows[0].childNodes[2].firstChild.getAttribute("aria-label"),
      "Field not loaded",
    );
    assert.equal(bodyRows[1].childNodes[2].textContent, "—");
    mounted.dispose();
  }

  // 6. Non-homogeneous root arrays, scalar arrays, empty arrays, partial arrays, depth-1 shells,
  //    and normal mapping roots are unaffected.
  {
    const { mb } = makeMb();
    const nonSubtableCases = [
      ["scalars", [1, 2, 3]],
      ["mixed", [{ id: 1 }, "scalar"]],
      ["empty", []],
      ["empty-objects", [{}, {}]],
      ["mapping", { title: "Acme", count: 42 }],
    ];
    for (const [name, data] of nonSubtableCases) {
      const host = doc.createElement("div");
      const handle = mountStructuredExcerpt(host, mb, {
        label: name,
        ext: ".json",
        path: `${name}.json`,
        pages: async () => createMemoryStructuredPages(data),
        openRecordTable: () => assert.fail(`${name} should not expose root Open as table`),
      });
      await turn();
      await turn();
      assert.equal(
        descendants(host, (el) => el.classList?.contains("structured-subtable")).length,
        0,
        `${name} must not render .structured-subtable`,
      );
      assert.equal(
        descendants(host, (el) => el.classList?.contains("structured-node-grid")).length,
        1,
        `${name} keeps standard .structured-node-grid`,
      );
      const panel = visiblePanel(host);
      assert.ok(panel);
      handle.dispose();
    }

    // Partial root array and depth-1 unloaded object shells stay on standard .structured-node-grid.
    for (const [name, page, opts] of [
      [
        "partial-root",
        {
          status: "ready",
          format: "yaml",
          preview: true,
          node: {
            kind: "array",
            child_count: 2,
            partial: true,
            record_table_pointer: "",
            record_table_columns: ["id"],
          },
          children: [
            {
              segment: 0,
              node: {
                kind: "object",
                child_count: 1,
                children: [{ segment: "id", node: { kind: "number", value: "1", child_count: 0 } }],
              },
            },
          ],
        },
        {},
      ],
      [
        "depth-1-shells",
        {
          status: "ready",
          format: "json",
          node: {
            kind: "array",
            child_count: 2,
            record_table_pointer: "",
            record_table_columns: ["id"],
          },
          children: [
            { segment: 0, node: { kind: "object", child_count: 1 } },
            { segment: 1, node: { kind: "object", child_count: 1 } },
          ],
        },
        { initialExpansion: { maxRows: 16, maxDepth: 1 } },
      ],
      [
        "empty-object-record-table",
        {
          status: "ready",
          format: "json",
          record_table: true,
          node: { kind: "array", child_count: 2 },
          children: [
            { segment: 0, node: { kind: "object", child_count: 0, children: [] } },
            { segment: 1, node: { kind: "object", child_count: 0, children: [] } },
          ],
        },
        {},
      ],
    ]) {
      const host = doc.createElement("div");
      const mounted = mountNodeTable(host, async () => page, opts);
      await mounted.ready;
      assert.equal(
        descendants(host, (el) => el.classList?.contains("structured-subtable")).length,
        0,
        `${name} must not render .structured-subtable`,
      );
      assert.equal(
        descendants(host, (el) => el.classList?.contains("structured-node-grid")).length,
        1,
        `${name} renders standard .structured-node-grid`,
      );
      mounted.dispose();
    }
  }

  // 7. RFC 6901 pointer contract: explicit "" root pointer (without record_table_columns)
  //    infers columns and exposes Open as table in both Compact table and Show items modes,
  //    while an empty-string key "" on a root mapping emits "/" (distinct from root "").
  {
    const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
    const openedRoot = [];
    const rootHost = doc.createElement("div");
    const rootMount = mountNodeTable(
      rootHost,
      async () => ({
        status: "ready",
        format: "json",
        document_count: 1,
        node: {
          kind: "array",
          child_count: 2,
          record_table_pointer: "",
        },
        children: [
          {
            segment: 0,
            node: {
              kind: "object",
              child_count: 2,
              children: [
                { segment: "k", node: scalar("v1") },
                { segment: "n", node: scalar("1", "number") },
              ],
            },
          },
          {
            segment: 1,
            node: {
              kind: "object",
              child_count: 2,
              children: [
                { segment: "k", node: scalar("v2") },
                { segment: "n", node: scalar("2", "number") },
              ],
            },
          },
        ],
        next_offset: null,
      }),
      {
        openRecordTable: (pointer) => openedRoot.push(pointer),
      },
    );
    await rootMount.ready;
    const sub = descendants(rootHost, (el) => el.classList?.contains("structured-subtable"))[0];
    assert.ok(sub, 'explicit RFC 6901 "" root pointer renders .structured-subtable');
    assert.deepEqual(
      descendants(sub, (el) => el.localName === "th").map((th) => th.textContent),
      ["k", "n"],
      'explicit "" root pointer infers columns when record_table_columns is omitted',
    );
    const compactOpenBtn = descendants(rootHost, (el) =>
      el.classList?.contains("structured-open-table-btn"),
    )[0];
    assert.ok(compactOpenBtn, 'explicit "" root pointer renders Open as table in Compact table');
    compactOpenBtn.listeners.get("click")();
    descendants(
      rootHost,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    const rawOpenBtn = descendants(rootHost, (el) =>
      el.classList?.contains("structured-open-table-btn"),
    )[0];
    assert.ok(rawOpenBtn, 'explicit "" root pointer renders Open as table in Show items');
    rawOpenBtn.listeners.get("click")();
    assert.deepEqual(openedRoot, ["", ""]);
    rootMount.dispose();

    // Empty-string key "" on a root mapping encodes as "/" under RFC 6901, distinct from root "".
    const openedEmptyKey = [];
    const emptyKeyHost = doc.createElement("div");
    const emptyKeyPages = createMemoryStructuredPages({ "": [{ a: 1, b: 2 }] });
    const emptyKeyMount = mountNodeTable(emptyKeyHost, emptyKeyPages.table, {
      openRecordTable: (pointer) => openedEmptyKey.push(pointer),
    });
    await emptyKeyMount.ready;
    const emptyKeyOpenBtn = descendants(emptyKeyHost, (el) =>
      el.classList?.contains("structured-open-table-btn"),
    )[0];
    assert.ok(emptyKeyOpenBtn, 'mapping key "" renders Open as table');
    emptyKeyOpenBtn.listeners.get("click")();
    assert.deepEqual(openedEmptyKey, ["/"]);
    emptyKeyMount.dispose();
  }

  // 8. Lifecycle guards: aborted Load 1 settling during Load 2 must not clear Load 2's busy
  //    state, and retained mode-toggle buttons clicked after dispose() must be no-ops.
  {
    const rows = Array.from({ length: 24 }, (_, i) => ({ id: i, name: `Row ${i}` }));
    const rawPages = createMemoryStructuredPages(rows);
    /** @type {Array<() => void>} */
    const releases = [];
    const host = doc.createElement("div");
    const mounted = mountNodeTable(host, async (pos, signal, depth, limit) => {
      if (pos.offset > 0) {
        return new Promise((resolve) => {
          releases.push(() => resolve(rawPages.table(pos, signal, depth, limit)));
        });
      }
      return rawPages.table(pos, signal, depth, limit);
    });
    await mounted.ready;

    // Load 1 -> Compact table (aborts Load 1) -> Show items -> Load 2 in flight.
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    const table1 = descendants(host, (el) => el.classList?.contains("structured-node-grid"))[0];
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "More…",
    )[0].listeners.get("click")();
    await turn();
    assert.equal(table1.getAttribute("aria-busy"), "true");
    assert.equal(releases.length, 1);

    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Compact table",
    )[0].listeners.get("click")();
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0].listeners.get("click")();
    const table2 = descendants(host, (el) => el.classList?.contains("structured-node-grid"))[0];
    descendants(
      host,
      (el) => el.localName === "button" && el.textContent === "More…",
    )[0].listeners.get("click")();
    await turn();
    assert.equal(table2.getAttribute("aria-busy"), "true");
    assert.equal(releases.length, 2);

    // Settling aborted Load 1 must leave Load 2 busy and untouched.
    releases[0]();
    await turn();
    await turn();
    assert.equal(
      table2.getAttribute("aria-busy"),
      "true",
      "aborted Load 1 finally must not clear Load 2 aria-busy",
    );
    assert.equal(
      table1.getAttribute("aria-busy"),
      "true",
      "aborted Load 1 finally must not mutate detached table1",
    );

    // Settling Load 2 clears busy and finishes paging all 24 rows.
    releases[1]();
    await turn();
    assert.equal(table2.getAttribute("aria-busy"), "false");
    assert.equal(
      descendants(host, (el) => el.localName === "button" && el.textContent === "More…").length,
      0,
    );
    mounted.dispose();

    // Retained Compact table / Show items buttons after dispose() must not call onSelect or mutate DOM.
    const selections = [];
    const postHost = doc.createElement("div");
    const postMount = mountNodeTable(postHost, rawPages.table, {
      onSelect: (pos) => selections.push(pos),
    });
    await postMount.ready;
    const retainedShowItems = descendants(
      postHost,
      (el) => el.localName === "button" && el.textContent === "Show items",
    )[0];
    retainedShowItems.listeners.get("click")();
    const retainedCompact = descendants(
      postHost,
      (el) => el.localName === "button" && el.textContent === "Compact table",
    )[0];
    const detachedContent = postHost.lastChild;
    const selectionsBeforeDispose = selections.length;
    postMount.dispose();
    retainedCompact.listeners.get("click")();
    assert.equal(
      selections.length,
      selectionsBeforeDispose,
      "post-dispose Compact table click must not invoke onSelect",
    );
    assert.equal(
      descendants(detachedContent, (el) => el.classList?.contains("structured-subtable")).length,
      0,
      "post-dispose Compact table click must not mutate detached content",
    );
    retainedShowItems.listeners.get("click")();
    assert.equal(
      descendants(detachedContent, (el) => el.classList?.contains("structured-node-grid")).length,
      1,
      "post-dispose Show items click must not re-render into detached content",
    );
  }

  console.log("structured excerpt root array OK");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
