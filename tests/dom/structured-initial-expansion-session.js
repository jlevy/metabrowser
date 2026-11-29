// Execute the production planner, file adapter, excerpt adapter and both renderers.
const assert = require("node:assert/strict");
const fixture = require("../fixtures/structured-initial-expansion.json");
const { FakeElement } = require("./pulls-test-dom.js");
class Element extends FakeElement {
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
require("../../src/metabrowser/static/structured-expansion.js");
require("../../src/metabrowser/static/structured-preview.js");
require("../../src/metabrowser/static/structured-tree.js");
const planner = globalThis.MetabrowserStructuredExpansion;
const tree = globalThis.__structuredTree;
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
        assert.equal(position.offset, 0, "no automatic paging");
        return structuredClone(current.pages[limit] ?? current.pages[16]);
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
      assert.deepEqual(treePolicy, policy, "both entry points pass the same context policy");
      assert.equal(requests.length, before + 1);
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
      dispose();
      views.get("tree").dispose();
      host.remove();
      treeHost.remove();
    }
  }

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
