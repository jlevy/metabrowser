// Execute the production planner, file adapter, excerpt adapter and both renderers.
const assert = require("node:assert/strict");
const fixture = require("../fixtures/structured-initial-expansion.json");
const { FakeElement } = require("./pulls-test-dom.js");
class Element extends FakeElement {
  scrollTop = 0;
  removeEventListener(name) {
    this.listeners.delete(name);
  }
  appendChild(node) {
    this.append(node);
    return node;
  }
}
const warning = process.emitWarning;
process.emitWarning = (message, ...args) => {
  if (!String(message).includes("is not specified and it doesn't parse as CommonJS")) {
    warning.call(process, message, ...args);
  }
};
require("../../src/metabrowser/static/structured-preview.js");
require("../../src/metabrowser/static/structured-tree.js");
let planner;
let tree;
function descendants(node, matches) {
  return node.childNodes.flatMap((child) => [
    ...(matches(child) ? [child] : []),
    ...descendants(child, matches),
  ]);
}
const turn = () => new Promise(setImmediate);
const tableRows = (host) => descendants(host, (node) => node.localName === "tr");
const toggles = (host) =>
  descendants(host, (node) => node.classes?.has("structured-branch-toggle"));
const openBranches = (host) =>
  toggles(host)
    .filter((node) => node.getAttribute("aria-expanded") === "true")
    .map((node) => node.closest("tr").firstChild.textContent);
function treeRows(host) {
  const viewport = descendants(host, (node) => node.classes?.has("tree-viewport"))[0];
  return [...viewport.markup.matchAll(/class="srow(?: |")/g)].length;
}
async function main() {
  const expansion = await import("../../src/metabrowser/static/structured-expansion.js");
  planner = { ...expansion, standalone: expansion.STANDALONE, embedded: expansion.EMBEDDED };
  tree = {
    ...globalThis.__structuredTree,
    renderInlineTree: expansion.createTreeRenderer(globalThis.__structuredTree.renderInlineTree),
  };
  const { mountNodeTable } = await import("../../src/metabrowser/static/structured-node-table.js");
  const { mountStructuredExcerpt } = await import(
    "../../src/metabrowser/static/structured-excerpt.js"
  );
  globalThis.document = {
    createElement: (tag) => new Element(tag),
    createComment: () => new Element("#comment"),
    body: new Element("body"),
  };
  globalThis.window = globalThis;
  const views = new Map();
  const modes = new Map();
  const requests = [];
  let current;
  let valuesHandle;
  let treePolicy;
  const mb = {
    perf: { measure: (_name, action) => action() },
    icons: {},
    registerView: (_kind, id, view) => views.set(id, view),
    loadStructuredTree: async () => ({
      ...globalThis.__structuredPreview,
      ...tree,
      renderInlineTree(host, value, options) {
        treePolicy = options.initialExpansion;
        return tree.renderInlineTree(host, value, options);
      },
    }),
    fetchPluginData: async () => ({ parsed: current.raw }),
    createStructuredPageReader: async () => ({
      table: async (position, _signal, depth, limit) => {
        requests.push({ position, depth, limit });
        if (position.offset) {
          assert.equal(position.offset, 14);
          assert.equal(limit, 14, "a capped root page still doubles its visible rows");
          return structuredClone(current.continuation);
        }
        const page = current.pages[limit];
        assert.ok(page, `missing recorded projection at limit ${limit}`);
        return structuredClone(page.same_as === undefined ? page : current.pages[page.same_as]);
      },
    }),
    async mountStructuredNodeTable(...args) {
      valuesHandle = mountNodeTable(...args);
      return valuesHandle;
    },
    navigation: { open: () => assert.fail("Source navigation is explicit") },
    ownDelegate() {},
    filterControls: {
      groupHtml: () => "controls",
      keepFocus: () => () => {},
      bind(host, { onChange }) {
        modes.set(host, onChange);
        return () => modes.delete(host);
      },
    },
  };
  globalThis.metabrowser = mb;
  await import("../../src/metabrowser/builtin_plugins/structured/index.js");
  const contexts = [];
  for (const [name, data] of Object.entries(fixture)) {
    current = data;
    for (const context of ["standalone", "embedded"]) {
      const policy = planner[context];
      const host = document.createElement("div");
      document.body.append(host);
      const before = requests.length;
      let treeHost;
      let dispose;
      if (context === "standalone") {
        const handle = await views.get("table").render(host, { path: "data.json" });
        await handle.ready;
        dispose = () => handle.dispose();
        treeHost = document.createElement("div");
        document.body.append(treeHost);
        await views.get("tree").render(treeHost, { path: "data.json" });
      } else {
        const handle = mountStructuredExcerpt(host, mb, {
          path: "doc.md",
          ext: ".json",
          label: "Excerpt",
          initialExpansion: policy,
          pages: () => mb.createStructuredPageReader(),
          readTree: () => current.raw,
        });
        await turn();
        await valuesHandle.ready;
        dispose = () => handle.dispose();
        modes.get(host.firstChild)("structured-excerpt-view", "Tree");
        await turn();
        treeHost = host.lastChild;
      }
      const valueCount = tableRows(host).length;
      const treeCount = treeRows(treeHost);
      assert.ok(valueCount <= policy.maxRows, `${context}/${name} Values ${valueCount}`);
      assert.ok(treeCount <= policy.maxRows, `${context}/${name} Tree ${treeCount}`);
      assert.deepEqual(
        planner.normalize(treePolicy),
        policy,
        "both entry points pass the same context policy",
      );
      assert.equal(requests.length, before + 1);
      assert.equal(requests[before].limit, context === "embedded" ? 15 : 16);
      const opened = openBranches(host);
      if (name === "mixed") {
        assert.ok(opened.includes("small") && opened.includes("roles"));
        assert.equal(opened.includes("wide"), context === "standalone");
        const planned = planner.plan(data.raw, policy, planner.rawPage);
        const rawRows = tree.materializeRows(data.raw, planned.expanded);
        assert.equal(rawRows.length, planned.rows, "the plan prices actual Tree rows");
        assert.ok(!rawRows.some((row) => row.key === "c"), "depth cap is structural");
        for (const key of ["wide", "small", "roles", "deep"]) {
          assert.equal(
            planned.expanded.has(`$/${Object.keys(data.raw).indexOf(key)}`),
            opened.includes(key),
            `${key} eligibility agrees across representations`,
          );
        }
      }
      if (name === "incomplete") {
        assert.deepEqual(opened, [], "an incomplete projection is never auto-fetched");
      }
      if (name === "mixed" && context === "embedded") {
        const wide = toggles(host).find(
          (node) => node.closest("tr").firstChild.textContent === "wide",
        );
        wide.listeners.get("click")();
        assert.ok(
          tableRows(host).length > policy.maxRows,
          "manual expansion can exceed the initial budget",
        );
        assert.equal(requests.length, before + 1, "a supplied complete page needs no read");
        wide.listeners.get("click")();
      }
      contexts.push({ shape: name, context, valuesRows: valueCount, treeRows: treeCount, opened });
      if (name === "large-root" && context === "embedded") {
        modes.get(host.firstChild)("structured-excerpt-view", "Table");
        await turn();
        const more = descendants(
          host,
          (node) => node.getAttribute?.("aria-label") === "More… values",
        )[0];
        more.listeners.get("click")();
        await turn();
        assert.equal(tableRows(host).length, 30, "header, doubled 28 rows and continuation");
      }
      dispose();
      views.get("tree").dispose();
      host.remove();
      treeHost.remove();
    }
  }

  const customDepths = [];
  for (const maxDepth of [0, 1, 2, 4, 9]) {
    const depth = Math.max(1, Math.min(4, maxDepth));
    const custom = fixture.mixed.custom;
    current = { raw: custom.raw, pages: { 16: custom.pages[depth] } };
    const host = document.createElement("div");
    const before = requests.length;
    const handle = mountStructuredExcerpt(host, mb, {
      path: "custom.json",
      ext: ".json",
      label: "Custom depth",
      initialExpansion: { maxRows: 32, maxDepth },
      pages: () => mb.createStructuredPageReader(),
      readTree: () => custom.raw,
    });
    await turn();
    await valuesHandle.ready;
    assert.equal(requests.at(-1).depth, depth);
    assert.equal(requests.at(-1).limit, 16);
    modes.get(host.firstChild)("structured-excerpt-view", "Tree");
    await turn();
    assert.equal(planner.normalize(treePolicy).maxDepth, maxDepth);
    const values = tableRows(host).length;
    const treeCount = treeRows(host.lastChild);
    assert.equal(values, maxDepth ? Math.min(maxDepth, 4) + 1 : 2);
    assert.equal(treeCount, maxDepth ? Math.min(maxDepth, 4) + 1 : 1);
    assert.equal(requests.length, before + 1);
    customDepths.push({ requested: maxDepth, wire: depth, values, tree: treeCount });
    handle.dispose();
  }

  // A pending continuation belongs to the descendant destroyed by an ancestor close.
  const pendingHost = document.createElement("div");
  const child = { kind: "object", child_count: 20 };
  let finishPage;
  let reads = 0;
  const pendingHandle = mountNodeTable(
    pendingHost,
    async ({ path, offset }) => {
      if (!path.length) {
        return {
          status: "ready",
          node: { kind: "object", child_count: 1 },
          children: [
            {
              segment: "outer",
              node: {
                kind: "object",
                child_count: 1,
                children: [{ segment: "inner", node: child }],
              },
            },
          ],
        };
      }
      reads += 1;
      if (offset) {
        return new Promise((resolve) => {
          finishPage = resolve;
        });
      }
      return {
        status: "ready",
        node: child,
        next_offset: 16,
        children: Array.from({ length: 16 }, (_, segment) => ({
          segment,
          node: { kind: "number", child_count: 0, value: String(segment) },
        })),
      };
    },
    { initialExpansion: "standalone" },
  );
  await pendingHandle.ready;
  toggles(pendingHost)[1].listeners.get("click")();
  await turn();
  const more = descendants(
    pendingHost,
    (node) => node.getAttribute?.("aria-label") === "More… in inner",
  )[0];
  more.listeners.get("click")();
  await turn();
  assert.equal(reads, 2);
  const parent = toggles(pendingHost)[0];
  parent.listeners.get("click")();
  parent.listeners.get("click")();
  assert.equal(toggles(pendingHost)[1].getAttribute("aria-expanded"), "false");
  finishPage({
    status: "ready",
    node: child,
    next_offset: null,
    children: [{ segment: 16, node: { kind: "string", child_count: 0, value: "obsolete" } }],
  });
  await turn();
  assert.ok(!pendingHost.textContent.includes("obsolete"));
  toggles(pendingHost)[1].listeners.get("click")();
  await turn();
  assert.equal(reads, 3, "recreated descendant reads a fresh first page");
  assert.equal(toggles(pendingHost)[1].getAttribute("aria-expanded"), "true");
  pendingHandle.dispose();

  const wideHost = document.createElement("div");
  const wideTree = tree.renderInlineTree(
    wideHost,
    Array.from({ length: 2000 }, (_, i) => i),
    {
      initialExpansion: "standalone",
    },
  );
  const viewport = wideHost.firstChild;
  const spacer = viewport.firstChild;
  assert.ok(spacer, "a small initial draw keeps the large-data virtualizer");
  const initialHeight = parseFloat(spacer.style.height);
  assert.match(spacer.markup, /data-path="\$"/, "the initially closed root is drawn");
  const rootButton = document.createElement("button");
  rootButton.className = "srow srow-container";
  rootButton.attributes.set("data-path", "$");
  viewport.listeners.get("click")({ target: rootButton });
  const manualTree = {
    logicalRows: parseFloat(spacer.style.height) / initialHeight,
    mountedRows: [...spacer.markup.matchAll(/class="srow-slot"/g)].length,
  };
  assert.equal(manualTree.logicalRows, 2001);
  assert.ok(manualTree.mountedRows > 1 && manualTree.mountedRows < 100);
  assert.match(spacer.markup, /data-path="\$\/0"/, "an expanded child is visible");
  viewport.listeners.get("click")({ target: rootButton });
  assert.equal(parseFloat(spacer.style.height), initialHeight);
  wideTree.dispose();

  // The planner never descends through a closed wide root, even with much more data.
  for (const size of [200, 20000]) {
    const raw = Object.fromEntries(Array.from({ length: size }, (_, i) => [i, { nested: i }]));
    const plan = planner.plan(raw, planner.standalone, planner.rawPage);
    assert.equal(plan.rows, 1);
    assert.equal(plan.expanded.size, 0);
  }
  assert.throws(() => planner.normalize({ maxRows: 0 }), RangeError);
  assert.throws(() => planner.normalize({ maxRows: 16, maxDepth: -1 }), RangeError);
  assert.equal(
    planner.plan({ a: { b: 1 } }, { maxRows: 16, maxDepth: 0 }, planner.rawPage).rows,
    1,
  );

  // An explicit collapse survives the enclosing branch's destructive redraw too.
  const leaf = { kind: "string", child_count: 0, value: "kept" };
  const inner = { kind: "object", child_count: 1, children: [{ segment: "leaf", node: leaf }] };
  const outer = { kind: "object", child_count: 1, children: [{ segment: "inner", node: inner }] };
  const host = document.createElement("div");
  const handle = mountNodeTable(
    host,
    async () => ({
      status: "ready",
      node: { kind: "object", child_count: 1 },
      children: [{ segment: "outer", node: outer }],
    }),
    { initialExpansion: planner.standalone },
  );
  await handle.ready;
  const outerToggle = toggles(host)[0];
  toggles(host)[1].listeners.get("click")();
  outerToggle.listeners.get("click")();
  outerToggle.listeners.get("click")();
  assert.equal(toggles(host)[1].getAttribute("aria-expanded"), "false");
  handle.dispose();
  console.log(
    JSON.stringify(
      {
        contexts,
        customDepths,
        manualTree,
        manual: "A collapsed descendant stays closed after reopening its parent.",
        reads: "One bounded projection per mount; no automatic continuation.",
      },
      null,
      2,
    ),
  );
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
