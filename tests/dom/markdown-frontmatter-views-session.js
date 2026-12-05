// The file envelope owns the metadata, and the article owns only its disclosure.
// Drive the same adapter and node table for a trusted and a sanitized article.
const assert = require("node:assert/strict");
const { FakeElement } = require("./pulls-test-dom.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

class Element extends FakeElement {
  open = false;
  get parentElement() {
    return this.parentNode;
  }
  querySelectorAll(selector) {
    assert.equal(selector, "pre > code > a[href]");
    const links = [];
    function visit(node) {
      if (
        node.localName === "a" &&
        node.getAttribute("href") &&
        node.parentElement?.localName === "code" &&
        node.parentElement.parentElement?.localName === "pre"
      ) {
        links.push(node);
      }
      for (const child of node.childNodes ?? []) {
        visit(child);
      }
    }
    visit(this);
    return links;
  }
  querySelector(selector) {
    if (selector === "pre.source-excerpt > code") {
      return this.find(
        (node) =>
          node.localName === "code" && node.parentElement?.classList.contains("source-excerpt"),
      );
    }
    if (selector.startsWith(":scope > ")) {
      const [name, classes] = selector.slice(9).split(".");
      return (
        this.childNodes.find(
          (child) =>
            (!name || child.localName === name) &&
            (!classes || child.classList?.contains(classes.split(":")[0])),
        ) ?? null
      );
    }
    return this.find((node) => node.classList?.contains(selector.slice(1)));
  }
  find(match) {
    if (match(this)) {
      return this;
    }
    return this.childNodes.map((node) => node.find?.(match)).find(Boolean);
  }
  prepend(node) {
    this.insertBefore(node, this.firstChild);
  }
  removeEventListener(name) {
    this.listeners.delete(name);
  }
}

function findTab(host, label) {
  const tab = host.find(
    (item) => item.getAttribute?.("role") === "tab" && item.textContent === label,
  );
  assert.ok(tab, label);
  return tab;
}

function visiblePanel(host) {
  return host.find((item) => item.getAttribute?.("role") === "tabpanel" && !item.hidden);
}

async function testFences(doc, mount, mountNodeTable, pageReader) {
  const { attachFencedViews } = await import(
    "../../src/metabrowser/builtin_plugins/markdown/fenced-views.js"
  );
  const host = doc.createElement("div");
  function code(id) {
    const pre = doc.createElement("pre");
    const text = doc.createElement("code");
    const marker = doc.createElement("a");
    marker.setAttribute("href", `#${id}`);
    text.append("Readable code", marker);
    pre.append(text);
    host.append(pre);
    return pre;
  }
  const yaml = code("yaml-marker");
  const json = code("json-marker");
  code("duplicate");
  code("duplicate");
  const lifetime = new AbortController();
  const reads = [];
  const mb = {
    mountStructuredNodeTable: async (...args) => mountNodeTable(...args),
    async mountStructuredExcerpt(element, options) {
      return mount(element, this, options);
    },
    async createStructuredPageReader(path, options) {
      return pageReader(this.fetchPluginData, path, options);
    },
    async fetchPluginData(_plugin, _hook, params) {
      const { fence_line: line, path, mtime_hash: revision } = params;
      assert.equal(path, "@pin:doc.md");
      assert.equal(revision, "exact");
      reads.push([line, params.source ? "Source" : params.tree ? "Tree" : "Table"]);
      if (params.source) {
        return { status: "ready", source_text: '\r\n{"key": null}\r\n', source_start_line: 12 };
      }
      if (params.tree) {
        return { status: "ready", tree_value: { key: null } };
      }
      assert.deepEqual(
        [JSON.parse(params.node), params.offset, params.depth, params.limit, params.presentation],
        [[], 0, 3, 16, "values"],
      );
      return {
        status: "ready",
        format: line === 4 ? "yaml" : "json",
        node: { kind: "string", child_count: 0, value: "sample" },
      };
    },
    async loadStructuredTree() {
      return {
        renderInlineTree(el, value) {
          assert.deepEqual(value, { key: null });
          el.textContent = "Tree";
          return {};
        },
      };
    },
    renderSourceView(el, { content, ext }, { lineStart }) {
      assert.equal(ext, ".json");
      assert.equal(lineStart, 1);
      el.textContent = content;
    },
  };
  attachFencedViews(
    host,
    "@pin:doc.md",
    "exact",
    [
      { id: "yaml-marker", opening_line: 4, format: "yaml" },
      { id: "json-marker", opening_line: 11, format: "json" },
      { id: "duplicate", opening_line: 19, format: "yaml" },
    ],
    mb,
    lifetime.signal,
  );
  const disclosures = host.childNodes.filter((node) => node.localName === "details");
  assert.equal(disclosures.length, 2);
  assert.equal(yaml.hidden, false);
  assert.equal(json.hidden, false);
  assert.equal(reads.length, 0);
  const turn = () => new Promise(setImmediate);
  for (const disclosure of disclosures) {
    disclosure.open = true;
    disclosure.listeners.get("toggle")();
    await turn();
  }
  assert.equal(yaml.hidden, true);
  assert.equal(json.hidden, true);
  const [yamlViews, jsonViews] = disclosures.map((node) =>
    node.querySelector(".managed-disclosure-content"),
  );
  findTab(jsonViews, "Tree").listeners.get("click")();
  await turn();
  assert.equal(visiblePanel(jsonViews).textContent, "Tree");
  findTab(jsonViews, "Source").listeners.get("click")();
  await turn();
  assert.ok(yamlViews.textContent.includes("sample"));
  assert.equal(visiblePanel(jsonViews).textContent, '\r\n{"key": null}\r\n');
  const result = { reads, source: visiblePanel(jsonViews).textContent };
  lifetime.abort();
  assert.ok(!host.find((node) => node.getAttribute?.("role") === "tablist"));
  assert.equal(yaml.hidden, false);
  assert.equal(json.hidden, false);
  return result;
}

async function testSourceRecovery(doc, mount, nodeTable, pageReader) {
  const turn = () => new Promise(setImmediate);
  const destinations = [];
  const path = "@pin:notes/data.yaml";
  const views = new Map();
  const calls = [];
  let response;
  const mb = {
    navigation: { open: (target, options) => destinations.push([target, options]) },
    loadStructuredTree: async () => ({}),
    registerView: (_kind, view, shape) => views.set(view, shape),
    createStructuredPageReader: (identity, options) =>
      pageReader(
        async (_plugin, _hook, query) => {
          assert.equal(query.path, identity);
          assert.equal(query.presentation, query.source ? undefined : "values");
          calls.push(query.source ? "Source" : "Values");
          if (response instanceof Error) {
            throw response;
          }
          return response;
        },
        identity,
        options,
      ),
    mountStructuredNodeTable: nodeTable,
    renderSourceView(el, { content }) {
      const pre = doc.createElement("pre");
      pre.className = "source-excerpt";
      const code = doc.createElement("code");
      code.textContent = content;
      pre.append(code);
      el.replaceChildren(pre);
    },
  };
  global.window = { metabrowser: mb };
  await import("../../src/metabrowser/builtin_plugins/structured/index.js");
  const host = doc.createElement("div");
  function action(label) {
    const button = host.find((el) => el.localName === "button" && el.textContent === label);
    assert.ok(button, label);
    const notice = button.parentElement.firstElementChild;
    assert.ok(notice.classList.contains("notice"), "the action sits beside its bordered message");
    assert.ok(!notice.contains(button), "the live status contains only the message");
    button.listeners.get("click")();
  }
  for (const [failure, message] of [
    [{ status: "too_large" }, "exceeds the Values view’s parsing limit"],
    [{ status: "invalid", diagnostic: "Duplicate mapping key" }, "Duplicate mapping key"],
    [{ status: "missing" }, "selected value is unavailable"],
    [Object.assign(new Error(), { status: 409 }), "file changed"],
    [new Error(), "Values view could not be loaded"],
  ]) {
    response = failure;
    const mounted = await views.get("table").render(host, { path });
    await mounted.ready;
    assert.ok(host.textContent.includes(message), host.textContent);
    action("View Source");
    assert.deepEqual(destinations.pop(), [{ path }, { viewId: "source" }]);
    mounted.dispose();
  }
  const embeddedPath = "@pin:article.md";
  let selected;
  const branch = nodeTable(
    host,
    async (position) =>
      position.path.length
        ? { status: "missing" }
        : {
            status: "ready",
            node: { kind: "object", child_count: 1 },
            children: [{ segment: "people", node: { kind: "array", child_count: 2 } }],
          },
    {
      openSource: (position) => {
        selected = position;
      },
    },
  );
  await branch.ready;
  host
    .find((element) => element.getAttribute?.("aria-expanded") === "false")
    .listeners.get("click")();
  await turn();
  action("View Source");
  assert.deepEqual(selected, { document: 0, path: ["people"], offset: 0 });
  branch.dispose();
  const options = {
    label: "Frontmatter",
    ext: ".yaml",
    path: embeddedPath,
    pages: () =>
      mb.createStructuredPageReader(embeddedPath, { revision: "exact", frontmatter: true }),
  };
  for (const available of [true, false]) {
    calls.length = 0;
    response = { status: "too_large" };
    const mounted = mount(host, mb, options);
    await turn();
    assert.deepEqual(calls, ["Values"]);
    response = available ? { status: "invalid", source_text: "key: [\r\n" } : { status: "missing" };
    action("View Source");
    await turn();
    assert.deepEqual(calls, ["Values", "Source"]);
    if (available) {
      assert.equal(visiblePanel(host).textContent, "key: [\r\n");
      assert.equal(destinations.length, 0);
    } else {
      action("View file in Source");
      assert.deepEqual(destinations.pop(), [{ path: embeddedPath }, { viewId: "source" }]);
    }
    mounted.dispose();
  }
  const scrollportTabStop = {};
  for (const scrollPanels of [false, true]) {
    response = { status: "too_large" };
    const mounted = mount(host, mb, { ...options, scrollPanels });
    await turn();
    response = { status: "ready", source_text: "key: value\r\n" };
    const sourceTab = findTab(host, "Source");
    sourceTab.listeners.get("click")();
    await turn();
    const panel = visiblePanel(host);
    const code = panel.querySelector("pre.source-excerpt > code");
    assert.equal(panel.tabIndex, scrollPanels ? -1 : 0);
    if (scrollPanels) {
      assert.equal(code.getAttribute("tabindex"), "0");
      assert.equal(code.getAttribute("role"), "region");
      assert.equal(code.getAttribute("aria-labelledby"), sourceTab.id);
      scrollportTabStop.focusesScrollport = true;
    } else {
      assert.equal(code.getAttribute("tabindex"), null);
      scrollportTabStop.defaultPanel = true;
    }
    findTab(host, "Values").listeners.get("click")();
    response = { status: "missing" };
    sourceTab.listeners.get("click")();
    await turn();
    assert.equal(
      visiblePanel(host).tabIndex,
      0,
      "a failed Source attempt restores the panel tab stop",
    );
    scrollportTabStop.unavailablePanel = true;
    mounted.dispose();
  }
  const failed = mount(host, mb, { ...options, pages: () => Promise.reject(new Error()) });
  await turn();
  action("View file in Source");
  assert.deepEqual(destinations.pop(), [{ path: embeddedPath }, { viewId: "source" }]);
  failed.dispose();
  let sourceAttempt;
  let finishSource;
  const pending = mount(host, mb, {
    ...options,
    pages: async () => ({
      table: async () => ({ status: "too_large" }),
      source(_position, signal) {
        sourceAttempt = signal;
        return new Promise((resolve) => {
          finishSource = resolve;
        });
      },
    }),
  });
  findTab(host, "Source").listeners.get("click")();
  await turn();
  findTab(host, "Values").listeners.get("click")();
  assert.ok(sourceAttempt.aborted);
  finishSource({ status: "ready", source_text: "stale excerpt" });
  await turn();
  assert.ok(!host.textContent.includes("stale excerpt"));
  pending.dispose();
  const { attachStructuredDisclosure } = await import(
    "../../src/metabrowser/builtin_plugins/markdown/structured-disclosure.js"
  );
  const details = doc.createElement("details");
  host.replaceChildren(details);
  details.append(doc.createElement("summary"));
  details.open = true;
  const lifetime = new AbortController();
  const logged = require("node:test").mock.method(console, "error", () => {});
  try {
    attachStructuredDisclosure(
      details,
      {
        ...mb,
        mountStructuredExcerpt: async () => {
          throw new Error("UI unavailable");
        },
      },
      options,
      lifetime.signal,
    );
    await turn();
    assert.equal(logged.mock.callCount(), 1);
  } finally {
    logged.mock.restore();
  }
  action("View file in Source");
  assert.deepEqual(destinations.pop(), [{ path: embeddedPath }, { viewId: "source" }]);
  lifetime.abort();
  return {
    standalone: path,
    excerpt: "Source",
    unavailableExcerpt: embeddedPath,
    staleTabReplyDiscarded: true,
    scrollportTabStop,
    pendingScrollportFocus: await testPendingScrollportFocus(doc, mount),
  };
}

async function testPendingScrollportFocus(doc, mount) {
  const result = {};
  for (const label of ["Tree", "Source"]) {
    result[label] = {};
    for (const state of ["ready", "movedAway", "failed"]) {
      let release;
      let fail;
      const pending = new Promise((resolve, reject) => {
        release = resolve;
        fail = reject;
      });
      let scrollport;
      const focusRequests = [];
      function draw(panel, source) {
        scrollport = doc.createElement(source ? "code" : "div");
        const focus = scrollport.focus.bind(scrollport);
        scrollport.focus = (options) => {
          focusRequests.push(options);
          focus();
        };
        if (source) {
          const pre = doc.createElement("pre");
          pre.className = "source-excerpt";
          pre.append(scrollport);
          panel.append(pre);
        } else {
          scrollport.className = "tree-viewport";
          panel.append(scrollport);
        }
      }
      const host = doc.createElement("div");
      const handle = mount(
        host,
        {
          mountStructuredNodeTable: async () => ({ dispose() {} }),
          renderSourceView: (panel) => draw(panel, true),
          loadStructuredTree: async () => ({
            renderInlineTree(panel) {
              draw(panel, false);
              return { dispose() {} };
            },
          }),
        },
        {
          label: "Pending view",
          ext: ".yaml",
          path: "pending.md",
          scrollPanels: true,
          pages: async () => ({ table() {}, tree: () => pending, source: () => pending }),
        },
      );
      findTab(host, label).listeners.get("click")();
      await new Promise(setImmediate);
      const panel = visiblePanel(host);
      assert.equal(panel.tabIndex, 0, "the pending view keeps the outer panel reachable");
      panel.focus();
      const outside = doc.createElement("button");
      if (state === "movedAway") {
        outside.focus();
      }
      if (state === "failed") {
        fail(new Error("unavailable"));
      } else {
        release(
          label === "Source" ? { status: "ready", source_text: "key: value" } : { key: "value" },
        );
      }
      await new Promise(setImmediate);
      const focused =
        doc.activeElement === scrollport
          ? "scrollport"
          : doc.activeElement === panel
            ? "panel"
            : "outside";
      const expected = state === "ready" ? "scrollport" : state === "failed" ? "panel" : "outside";
      assert.equal(
        focused,
        expected,
        `${label} ${state}: only focus still on the pending panel transfers`,
      );
      assert.deepEqual(focusRequests, state === "ready" ? [{ preventScroll: true }] : []);
      assert.equal(panel.tabIndex, state === "failed" ? 0 : -1);
      result[label][state] = focused;
      handle.dispose();
    }
  }
  return result;
}

async function main() {
  const { attachFrontmatter } = await import(
    "../../src/metabrowser/builtin_plugins/markdown/frontmatter-view.js"
  );
  const { mountNodeTable } = await import("../../src/metabrowser/static/structured-node-table.js");
  const { mountStructuredExcerpt } = await import(
    "../../src/metabrowser/static/structured-excerpt.js"
  );
  const { createStructuredPageReader } = await import(
    "../../src/metabrowser/static/structured-page-reader.js"
  );
  let clipboard;
  const doc = {
    createElement: (tag) => new Element(tag),
    createComment: () => new Element("#comment"),
    defaultView: {
      navigator: {
        clipboard: {
          async writeText(text) {
            clipboard = text;
          },
        },
      },
      metabrowser: {
        createLoadingProgress: require("./sdk-ref-fixture.js").refHelpers().createLoadingProgress,
        icons: {},
        ownDelegate() {},
        showCopyResult(_button, writing) {
          void writing;
        },
      },
    },
  };
  global.document = doc;
  const summaryText = [];
  for (const inert of [false, true]) {
    const host = doc.createElement("div");
    const article = doc.createElement("article");
    article.className = inert ? "kpress-doc kpress-inert" : "kpress-doc";
    const prose = doc.createElement("div");
    prose.className = "kpress-doc-layout";
    prose.textContent = "Readable prose";
    if (!inert) {
      const details = doc.createElement("details");
      details.className = "kpress-frontmatter";
      const summary = doc.createElement("summary");
      summary.textContent = "Frontmatter";
      details.append(summary);
      article.append(details);
    }
    article.append(prose);
    host.append(article);
    const lifetime = new AbortController();
    const fetches = [];
    let treeDisposed = 0;
    const raw = {
      frontmatter: { title: "Workshop", roles: ["host", "editor"] },
      mtime_hash: "revision",
    };
    const exact = "[host,\r\n editor]";
    const path = "@pin:doc.md";
    attachFrontmatter(
      host,
      path,
      raw,
      {
        mountStructuredNodeTable: async (...args) => mountNodeTable(...args),
        async mountStructuredExcerpt(host, options) {
          return mountStructuredExcerpt(host, this, options);
        },
        async createStructuredPageReader(path, options) {
          return createStructuredPageReader(this.fetchPluginData, path, options);
        },
        async fetchPluginData(_, __, params) {
          assert.equal(params.path, path);
          assert.equal(params.mtime_hash, "revision");
          const address = JSON.parse(params.node);
          fetches.push(address);
          if (params.copy) {
            assert.equal(params.copy, "row");
            assert.deepEqual(address, ["roles"]);
            return { status: "ready", copy_text: `roles: ${exact}` };
          }
          if (params.source) {
            assert.deepEqual(address, ["roles"]);
            return { status: "ready", source_text: exact, source_start_line: 7 };
          }
          assert.deepEqual(
            [params.offset, params.depth, params.limit, params.presentation],
            [0, address.length ? 1 : 3, 16, "values"],
          );
          const array = { kind: "array", child_count: 2, preview: "[host, editor]" };
          return !address.length
            ? {
                status: "ready",
                format: "yaml",
                node: { kind: "object", child_count: 2 },
                children: [
                  { segment: "roles", node: array },
                  {
                    segment: "title",
                    node: { kind: "string", value: "Workshop", child_count: 0 },
                  },
                ],
              }
            : {
                status: "ready",
                format: "yaml",
                node: array,
                children: ["host", "editor"].map((value, segment) => ({
                  segment,
                  node: { kind: "string", value, child_count: 0 },
                })),
              };
        },
        async loadStructuredTree() {
          return {
            renderInlineTree(el, value) {
              assert.deepEqual(value, ["host", "editor"]);
              el.textContent = "Tree of roles";
              return {
                dispose() {
                  treeDisposed++;
                },
              };
            },
          };
        },
        renderSourceView(el, { content, ext }, { lineStart }) {
          assert.equal(lineStart, 1);
          assert.equal(ext, ".yaml");
          assert.equal(content, exact);
          const wrap = doc.createElement("div");
          wrap.className = "content-copy-wrap";
          wrap.textContent = content;
          el.append(wrap);
        },
      },
      lifetime.signal,
    );
    const details = article.firstChild;
    assert.equal(details.open, true);
    const turn = () => new Promise(setImmediate);
    await turn();
    const shownOnOpen = fetches.map((address) => [...address]);
    assert.deepEqual(shownOnOpen, [[]], "opening the document draws Values once");
    assert.ok(host.querySelector(".structured-node-grid"));
    const tabs = host.find((item) => item.getAttribute?.("role") === "tablist");
    const initialTab = tabs.childNodes.find(
      (item) => item.getAttribute("aria-selected") === "true",
    );
    const labels = tabs.childNodes.map((item) => item.textContent);
    assert.deepEqual(labels, ["Values", "Tree", "Source"]);
    assert.equal(initialTab.textContent, "Values");
    assert.equal(visiblePanel(host).id, initialTab.getAttribute("aria-controls"));
    initialTab.focus();
    let handled = false;
    const arrow = {
      key: "ArrowLeft",
      preventDefault: () => {
        handled = true;
      },
      stopPropagation() {},
    };
    const onTabKey = initialTab.listeners.get("keydown");
    for (const modifier of ["altKey", "ctrlKey", "metaKey", "shiftKey"]) {
      onTabKey({ ...arrow, [modifier]: true });
      assert.equal(handled, false, `the browser keeps ${modifier} chords`);
      assert.equal(doc.activeElement, initialTab, "a chord does not move focus");
    }
    onTabKey(arrow);
    assert.equal(handled, true);
    assert.equal(doc.activeElement, findTab(host, "Source"), "focus wraps without a new request");
    assert.equal(initialTab.getAttribute("aria-selected"), "true");
    // Setting the native open attribute schedules a toggle after attachment.
    details.listeners.get("toggle")();
    await turn();
    assert.deepEqual(fetches, shownOnOpen, "the native toggle keeps the initial mount");
    async function click(label) {
      const item = host.find(
        (node) =>
          node.localName === "button" &&
          (node.textContent === label || node.getAttribute?.("aria-label") === label),
      );
      assert.ok(item, label);
      item.listeners.get("click")();
      await turn();
    }
    const rolesRow = host.find(
      (node) => node.localName === "tr" && node.firstChild?.textContent === "roles",
    );
    const disclosure = rolesRow.find((node) => node.getAttribute?.("aria-expanded") === "false");
    const preview = rolesRow.querySelector(".structured-branch-preview");
    const count = rolesRow.querySelector(".structured-branch-count");
    assert.equal(preview.textContent, "[host, editor]");
    assert.equal(count.textContent, "(2 items)");
    assert.equal(disclosure.localName, "button");
    assert.ok(disclosure.contains(preview) && disclosure.contains(count));
    assert.ok(!disclosure.textContent.includes("More"));
    const openRoles = disclosure.getAttribute("aria-label");
    assert.match(openRoles, /^Expand roles: /);
    assert.ok(openRoles.includes(preview.textContent) && openRoles.includes(count.textContent));
    await click(openRoles);
    assert.equal(disclosure.getAttribute("aria-expanded"), "true");
    assert.match(disclosure.getAttribute("aria-label"), /^Collapse roles: /);
    assert.deepEqual(fetches, [[], ["roles"]]);
    assert.ok(host.textContent.includes("editor"));
    const titleRow = host.find(
      (node) => node.localName === "tr" && node.firstChild?.textContent === "title",
    );
    const beforeLeafCopy = fetches.length;
    const keyCopy = titleRow.find((node) => node.getAttribute?.("aria-label") === "Copy key");
    keyCopy.listeners.get("click")();
    await turn();
    assert.equal(clipboard, "title");
    const leaf = { key: clipboard };
    const valueCopy = titleRow.find((node) => node.getAttribute?.("aria-label") === "Copy value");
    valueCopy.listeners.get("click")();
    await turn();
    assert.equal(clipboard, "Workshop");
    leaf.value = clipboard;
    assert.equal(fetches.length, beforeLeafCopy, "leaf copies need no source request");
    await click("Copy roles");
    assert.equal(clipboard, `roles: ${exact}`);
    await click("Tree");
    assert.ok(host.textContent.includes("Tree of roles"));
    await click("Source");
    assert.equal(treeDisposed, 1);
    assert.equal(host.querySelector(".content-copy-wrap").textContent, exact);
    await click("Values");
    assert.ok(host.textContent.includes("editor"));
    details.open = false;
    details.listeners.get("toggle")();
    assert.ok(!host.find((item) => item.getAttribute?.("role") === "tablist"));
    assert.equal(details.textContent, "Frontmatter");
    assert.equal(prose.textContent, "Readable prose");
    const opened = [...fetches];
    details.open = true;
    details.listeners.get("toggle")();
    await turn();
    assert.ok(host.querySelector(".structured-node-grid"));
    assert.ok(!host.querySelector(".content-copy-wrap"));
    assert.deepEqual(fetches.slice(opened.length), shownOnOpen);
    lifetime.abort();
    assert.equal(details.listeners.has("toggle"), false);
    summaryText.push({
      article: inert ? "sanitized" : "trusted",
      tabs: labels,
      onDocumentOpen: initialTab.textContent,
      disclosure: openRoles,
      opened,
      leaf,
      row: clipboard,
      copied: exact,
      prose: prose.textContent,
    });
  }
  console.log(JSON.stringify(summaryText, null, 2));
  const fences = await testFences(
    doc,
    mountStructuredExcerpt,
    mountNodeTable,
    createStructuredPageReader,
  );
  console.log(JSON.stringify(fences, null, 2));
  console.log(
    JSON.stringify(
      await testSourceRecovery(
        doc,
        mountStructuredExcerpt,
        mountNodeTable,
        createStructuredPageReader,
      ),
      null,
      2,
    ),
  );
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
