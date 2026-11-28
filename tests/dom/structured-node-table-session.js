// Drive the same paged node table that the standalone file view mounts.
const assert = require("node:assert/strict");
const { FakeElement } = require("./pulls-test-dom.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

function descendants(node, matches) {
  return node.childNodes.flatMap((child) => [
    ...(matches(child) ? [child] : []),
    ...descendants(child, matches),
  ]);
}

function branchButton(node) {
  return descendants(node, (child) => child.classes?.has("structured-branch-toggle"))[0];
}

async function testInlineCopy(mountNodeTable) {
  const { createSdkSandbox } = require("./sdk-sandbox.js");
  const { createStructuredPageReader } = await import(
    "../../src/metabrowser/static/structured-page-reader.js"
  );
  const previousDocument = global.document;
  const runs = [];
  for (const promised of [false, true]) {
    const writes = [];
    const view = createSdkSandbox({ setTimeout: () => 0 });
    view.navigator = { clipboard: { writeText: async (text) => writes.push(text) } };
    if (promised) {
      view.ClipboardItem = class {
        constructor(parts) {
          this.parts = parts;
        }
      };
      view.navigator.clipboard.write = async ([item]) => {
        writes.push(await (await item.parts["text/plain"]).text());
      };
    }
    global.document = {
      defaultView: view,
      createElement: (tag) => new FakeElement(tag),
      createComment: () => new FakeElement("#comment"),
    };
    const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
    const object = (children, partial = false) => ({
      kind: "object",
      child_count: children.length,
      partial,
      children: children.map(([segment, node]) => ({ segment, node })),
    });
    const requests = [];
    const mounted = [];
    async function mount(node, copied = "") {
      const reader = createStructuredPageReader(async (_plugin, _route, query) => {
        requests.push(query);
        return query.copy
          ? { status: "ready", copy_text: copied }
          : { status: "ready", mtime_hash: "copy-revision", node, children: node.children };
      }, "example.yaml");
      const host = document.createElement("div");
      const handle = mountNodeTable(host, reader.table, { copyRow: reader.copyRow });
      mounted.push(handle);
      await handle.ready;
      return { host, handle };
    }
    function row(host, key) {
      const found = descendants(
        host,
        (item) => item.localName === "tr" && item.firstChild?.scope === "row",
      ).find((item) => item.firstChild.textContent === key);
      assert.ok(found, key);
      assert.equal(
        found.childNodes.length,
        2,
        "copy controls stay inline, without an action column",
      );
      return found;
    }
    async function copy(cell, label, expected) {
      const control = descendants(cell, (item) => item.getAttribute?.("aria-label") === label)[0];
      assert.ok(control, label);
      assert.equal(control.parentNode.childNodes[1], control, "the icon follows its key or value");
      assert.equal(
        control.closest(".structured-branch-toggle"),
        null,
        "copy is outside disclosure",
      );
      const before = writes.length;
      control.listeners.get("click")();
      await new Promise(setImmediate);
      assert.equal(writes.length, before + 1);
      assert.equal(writes.at(-1), expected);
      assert.equal(control.dataset.tipText, "Copied");
      return control;
    }
    try {
      const whitespace = "  first\nsecond\t ";
      const decodedKey = ' \tquoted "key"\n';
      const { host, handle } = await mount(
        object([
          ["", scalar(whitespace)],
          [decodedKey, scalar('unquoted "value"\\suffix')],
          ["large", scalar("9007199254740993", "number")],
          ["negativeZero", scalar("-0", "number")],
          ["flag", scalar(false)],
          ["nil", scalar(null, "null")],
          ["group", object([["inside", scalar("complete")]])],
          ["partial", object([["safe", scalar("kept")]], true)],
        ]),
        "group:\n  inside: complete\n",
      );
      const empty = row(host, '""');
      const retired = await copy(empty.childNodes[0], "Copy key", "");
      await copy(empty.childNodes[1], "Copy value", whitespace);
      await copy(row(host, decodedKey).childNodes[0], "Copy key", decodedKey);
      await copy(row(host, decodedKey).childNodes[1], "Copy value", 'unquoted "value"\\suffix');
      for (const [key, expected] of [
        ["large", "9007199254740993"],
        ["negativeZero", "-0"],
        ["flag", "false"],
        ["nil", "null"],
      ]) {
        await copy(row(host, key).childNodes[1], "Copy value", expected);
      }
      const incomplete = row(host, "partial");
      assert.equal(incomplete.childNodes[1].firstChild.childNodes.length, 1);
      await copy(incomplete.childNodes[0], "Copy key", "partial");
      await copy(row(host, "safe").childNodes[1], "Copy value", "kept");
      assert.equal(requests.length, 1, "key and leaf copies use only the displayed projection");
      const group = row(host, "group");
      const disclosure = branchButton(group);
      const expanded = disclosure.getAttribute("aria-expanded");
      await copy(group.childNodes[1], "Copy group", "group:\n  inside: complete\n");
      assert.equal(disclosure.getAttribute("aria-expanded"), expanded);
      assert.equal(requests.at(-1).copy, "row");
      assert.equal(requests.at(-1).mtime_hash, "copy-revision");
      assert.equal(requests.at(-1).node, '["group"]');
      handle.dispose();
      const copiedBeforeDisposal = writes.length;
      retired.listeners.get("click")();
      await new Promise(setImmediate);
      assert.equal(writes.length, copiedBeforeDisposal);

      const sequence = await mount(
        {
          kind: "array",
          child_count: 2,
          children: [
            { segment: 0, node: { kind: "object", child_count: 1 } },
            { segment: 1, node: scalar("\nitem ") },
          ],
        },
        "{inside: complete}",
      );
      await copy(row(sequence.host, "0").childNodes[0], "Copy index", "0");
      await copy(row(sequence.host, "1").childNodes[1], "Copy value", "\nitem ");
      await copy(row(sequence.host, "0").childNodes[1], "Copy 0", "{inside: complete}");
      assert.equal(requests.at(-1).copy, "row");
      assert.equal(requests.at(-1).mtime_hash, "copy-revision");
      assert.equal(requests.at(-1).node, "[0]");

      const root = await mount(scalar("\troot\n"));
      const rootButtons = descendants(root.host, (item) => item.localName === "button");
      assert.equal(rootButtons.length, 1, "a scalar root has only its value control");
      const beforeRootCopy = requests.length;
      await copy(root.host, "Copy value", "\troot\n");
      assert.equal(requests.length, beforeRootCopy);
      const emptyContainer = await mount(object([]), "{}");
      await copy(emptyContainer.host, "Copy value", "{}");
      assert.equal(requests.at(-1).node, "[]");
      assert.equal(requests.at(-1).copy, "row");
      runs.push(writes);
    } finally {
      for (const handle of mounted) {
        handle.dispose();
      }
      global.document = previousDocument;
    }
  }
  assert.deepEqual(runs[0], runs[1], "both clipboard APIs receive the same exact text");
  return { clipboardAPIs: ["writeText", "write"], copied: runs[0] };
}

// Stand in only for the shared notice's HTML; the renderer owns its paired controls,
// request lifetime, retry, and replacement. The production reader owns query state.
async function testContinuation(mountNodeTable) {
  const { createStructuredPageReader } = await import(
    "../../src/metabrowser/static/structured-page-reader.js"
  );
  class Element extends FakeElement {
    querySelectorAll(selector) {
      const [tag, className] = selector.split(".");
      const found = [];
      function visit(parent) {
        for (const child of parent.childNodes) {
          if (!(child instanceof Element)) {
            continue;
          }
          if ((!tag || child.localName === tag) && (!className || child.classes.has(className))) {
            found.push(child);
          }
          visit(child);
        }
      }
      visit(this);
      return found;
    }
    querySelector(selector) {
      return this.querySelectorAll(selector)[0] ?? null;
    }
    set innerHTML(markup) {
      if (!markup.startsWith("notice:")) {
        super.innerHTML = markup;
        return;
      }
      const { readout, placement, label, showControl } = JSON.parse(markup.slice(7));
      const notice = new Element("div");
      notice.className = "partial-notice";
      notice.dataset.placement = placement;
      notice.append(label);
      const text = new Element("span");
      text.className = "partial-notice-readout";
      text.textContent = readout;
      notice.append(text);
      if (showControl) {
        const button = new Button("button");
        button.className = "metabrowser-load-more";
        button.textContent = "Load more";
        notice.append(button);
      }
      this.replaceChildren(notice);
    }
  }
  class Button extends Element {}
  const previousDocument = global.document;
  const previousButton = global.HTMLButtonElement;
  global.document = {
    createElement: (tag) => (tag === "button" ? new Button(tag) : new Element(tag)),
    createComment: () => new Element("#comment"),
  };
  global.HTMLButtonElement = Button;
  const partialNotice = ({ readout }, placement, { action, ...options }) => {
    assert.equal(action, null, "the continuation is owned by this mount");
    return `notice:${JSON.stringify({ readout, placement, ...options })}`;
  };
  const page = (names, preview = false) => ({
    status: "ready",
    mtime_hash: "revision-1",
    preview,
    can_load_more: preview,
    node: { kind: "object", child_count: names.length, partial: preview },
    children: names.map((segment) => ({
      segment,
      node: { kind: "string", child_count: 0, value: segment },
    })),
  });
  const requests = [];
  let resolve;
  let reject;
  let waiting = true;
  const reader = createStructuredPageReader(async (_plugin, _route, query, { signal }) => {
    requests.push({ query, signal });
    if (requests.length === 1) {
      return page(["first"], true);
    }
    if (waiting) {
      return new Promise((done, fail) => {
        resolve = done;
        reject = fail;
      });
    }
    return {
      ...page(["second"]),
      source_text: "second",
      copy_text: "second",
      tree_value: "second",
    };
  }, "example.yaml");
  const host = new Element("div");
  const mounted = mountNodeTable(host, reader.table, { loadMore: reader.loadMore, partialNotice });
  try {
    await mounted.ready;
    const grid = host.querySelector("table");
    const rows = grid.querySelector("tbody").childNodes;
    const content = host.lastChild;
    const [top, bottom] = host.querySelectorAll("button.metabrowser-load-more");
    assert.ok(top && bottom, "both ends of a preview offer continuation");
    const firstAttempt = top.listeners.get("click")();
    await bottom.listeners.get("click")();
    assert.equal(requests.length, 2, "paired controls share one pending read");
    assert.ok(top.disabled && bottom.disabled);
    assert.equal(content.getAttribute("aria-busy"), "true");
    assert.equal(host.querySelector("table"), grid);
    reject(new Error("connection interrupted"));
    await firstAttempt;
    assert.equal(host.querySelector("table"), grid);
    assert.equal(grid.querySelector("tbody").childNodes, rows);
    assert.ok(!top.disabled && !bottom.disabled);
    assert.equal(content.getAttribute("aria-busy"), null);
    const failure = host
      .querySelectorAll(".partial-notice-readout")
      .map((item) => item.textContent);
    assert.equal(failure.length, 2);
    assert.equal(failure[0], failure[1]);
    assert.ok(failure[0].includes("could not be loaded"));

    const retry = bottom.listeners.get("click")();
    assert.equal(requests.length, 3);
    waiting = false;
    resolve(page(["first", "second"]));
    await retry;
    assert.equal(requests.length, 3, "install the expanded response without reading it again");
    assert.notEqual(host.querySelector("table"), grid);
    const expandedRows = host
      .querySelector("tbody")
      .childNodes.map((row) => row.firstChild.textContent);
    assert.deepEqual(expandedRows, ["first", "second"]);
    assert.equal(host.querySelectorAll("button.metabrowser-load-more").length, 0);
    assert.equal(host.lastChild.getAttribute("aria-busy"), null);
    assert.deepEqual(
      requests.map(({ query }) => query.values_window ?? "initial"),
      ["initial", "expanded", "expanded"],
    );
    assert.ok(requests.slice(1).every(({ query }) => query.mtime_hash === "revision-1"));

    const selected = { document: 0, path: ["second"], offset: 0 };
    const signal = new AbortController().signal;
    await reader.table(selected, signal, 1);
    await reader.source(selected, signal);
    assert.equal(await reader.tree(selected, signal), "second");
    assert.equal(await reader.copyRow(selected, signal), "second");
    for (const request of requests.slice(3)) {
      assert.equal(request.query.values_window, "expanded");
      assert.equal(request.query.mtime_hash, "revision-1");
      assert.equal(request.query.node, '["second"]');
      assert.equal(request.signal, signal);
    }

    const abortRequests = [];
    let finish;
    const abortReader = createStructuredPageReader(async (_plugin, _route, query, { signal }) => {
      abortRequests.push({ query, signal });
      return query.values_window
        ? new Promise((done) => {
            finish = done;
          })
        : page(["kept"], true);
    }, "example.yaml");
    const abortHost = new Element("div");
    const abortMount = mountNodeTable(abortHost, abortReader.table, {
      loadMore: abortReader.loadMore,
      partialNotice,
    });
    await abortMount.ready;
    const retained = abortHost.querySelector("table");
    const control = abortHost.querySelector("button.metabrowser-load-more");
    const pending = control.listeners.get("click")();
    abortMount.dispose();
    assert.equal(abortRequests[1].signal.aborted, true);
    finish(page(["obsolete"]));
    await pending;
    assert.equal(abortHost.querySelector("table"), retained);
    assert.ok(!abortHost.textContent.includes("obsolete"));
    await control.listeners.get("click")();
    assert.equal(abortRequests.length, 2, "a disposed control cannot retry");
    await abortReader.table(selected, signal, 1);
    assert.equal(
      abortRequests[2].query.values_window,
      undefined,
      "an aborted expansion is not kept",
    );
    const terminalFailures = [];
    for (const [response, rejection, expected] of [
      [{ status: "too_large" }, null, "parsing limit"],
      [null, { status: 409 }, "file changed"],
    ]) {
      const terminalHost = new Element("div");
      const terminalMount = mountNodeTable(terminalHost, async () => page(["kept"], true), {
        partialNotice,
        loadMore: async () => {
          if (rejection) {
            throw Object.assign(new Error("stale revision"), rejection);
          }
          return response;
        },
      });
      try {
        await terminalMount.ready;
        const retained = terminalHost.querySelector("table");
        const controls = terminalHost.querySelectorAll("button.metabrowser-load-more");
        await controls[0].listeners.get("click")();
        assert.equal(terminalHost.querySelector("table"), retained);
        assert.ok(controls.every((control) => control.hidden || !terminalHost.contains(control)));
        const readouts = terminalHost.querySelectorAll(".partial-notice-readout");
        assert.equal(readouts.length, 2);
        assert.ok(readouts.every((item) => item.textContent.includes(expected)));
        assert.equal(terminalHost.lastChild.getAttribute("aria-busy"), null);
        terminalFailures.push(
          `${readouts[0].textContent} Original rows retained; controls retired.`,
        );
      } finally {
        terminalMount.dispose();
      }
    }
    return {
      requests: requests.slice(0, 3).map(({ query }) => query.values_window ?? "initial"),
      pairedControls: "one pending request; both disabled",
      failure: `${failure[0]} Original rows retained; both controls can retry.`,
      expandedRows,
      followingReads: "table, Source, Tree and copy keep the expanded window and pinned revision",
      disposal: "aborts the read, ignores its late answer and does not retain the expanded window",
      terminalFailures,
    };
  } finally {
    mounted.dispose();
    global.document = previousDocument;
    if (previousButton === undefined) {
      delete global.HTMLButtonElement;
    } else {
      global.HTMLButtonElement = previousButton;
    }
  }
}

async function main() {
  const { mountNodeTable } = await import("../../src/metabrowser/static/structured-node-table.js");
  global.document = {
    createElement: (tag) => new FakeElement(tag),
    createComment: () => new FakeElement("#comment"),
  };
  const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
  const array = (children, child_count = children.length) => ({
    kind: "array",
    child_count,
    children: children.map((node, segment) => ({ segment, node })),
  });
  const object = (children, child_count = children.length) => ({
    kind: "object",
    child_count,
    children: children.map(([segment, node]) => ({ segment, node })),
  });
  const summaries = [];
  function visibleText(node) {
    if (node.hidden) {
      return "";
    }
    return node.childNodes?.length ? node.childNodes.map(visibleText).join("") : node.textContent;
  }
  for (const [node, expected, total] of [
    [array([scalar("host"), scalar("editor")]), '["host", "editor"]', "2 items"],
    [
      object([
        ["a", scalar(1)],
        ["b", array([scalar(true), scalar(null, "null")])],
      ]),
      '{"a": 1, "b": [true, null]}',
      "2 keys",
    ],
    [object([['quote"', scalar("line\nnext")]]), '{"quote\\"": "line\\nnext"}', "1 key"],
    [array([scalar("9007199254740993", "number")]), "[9007199254740993]", "1 item"],
    [array([scalar(1)], 12), "[1, …] (12 items)", "12 items"],
    [object([], 2), "{…} (2 keys)", "2 keys"],
  ]) {
    const previewHost = document.createElement("div");
    const preview = mountNodeTable(previewHost, async () => ({
      status: "ready",
      node: object([], 1),
      children: [{ segment: "value", node }],
    }));
    await preview.ready;
    const toggle = branchButton(previewHost);
    assert.equal(visibleText(toggle), expected);
    assert.equal(toggle.getAttribute("aria-label"), `${toggle.firstChild.textContent} (${total})`);
    assert.ok(toggle.dataset.tipText.includes(total));
    assert.equal(toggle.lastChild.getAttribute("aria-hidden"), "true");
    summaries.push(expected);
    preview.dispose();
  }
  const boundedHost = document.createElement("div");
  const bounded = mountNodeTable(boundedHost, async () => ({
    status: "ready",
    node: object([], 1),
    children: [{ segment: "value", node: array([scalar("x".repeat(10_000))], 100) }],
  }));
  await bounded.ready;
  const boundedToggle = branchButton(boundedHost);
  assert.ok(boundedToggle.textContent.startsWith('["'));
  assert.ok(boundedToggle.textContent.includes("…"));
  assert.ok(boundedToggle.textContent.endsWith("(100 items)"));
  assert.ok(boundedToggle.textContent.length < 120);
  bounded.dispose();

  const previewHost = document.createElement("div");
  const partialMap = {
    ...object([["first", scalar("a".repeat(55) + "🙂".repeat(60))]]),
    partial: true,
  };
  const positionsOpened = [];
  const preview = mountNodeTable(
    previewHost,
    async () => ({
      status: "ready",
      preview: true,
      node: { ...object([], 1), partial: true },
      children: [{ segment: "entries", node: partialMap }],
    }),
    {
      openSource: (position) => positionsOpened.push(position),
      copyRow: async () => "example",
    },
  );
  await preview.ready;
  const notice = previewHost.lastChild.firstChild.firstChild;
  assert.ok(notice.textContent.includes("first complete YAML values"));
  notice.lastChild.listeners.get("click")();
  assert.deepEqual(positionsOpened, [{ document: 0, path: [], offset: 0 }]);
  const previewRows = previewHost.lastChild.lastChild.lastChild.childNodes;
  const parent = previewRows[0];
  assert.ok(parent.childNodes[1].textContent.includes("at least 1 key"));
  assert.ok(!/\\ud[89ab][0-9a-f]{2}/i.test(parent.childNodes[1].textContent));
  assert.equal(parent.childNodes.length, 2);
  assert.equal(parent.childNodes[1].firstChild.childNodes.length, 1);
  assert.equal(
    previewRows[1].childNodes[1].firstChild.lastChild.getAttribute("aria-label"),
    "Copy value",
  );
  preview.dispose();

  const observed = [];
  document.defaultView = {
    ResizeObserver: class {
      constructor(callback) {
        this.callback = callback;
        observed.push(this);
      }
      observe(target) {
        this.target = target;
      }
      disconnect() {
        this.disconnected = true;
      }
    },
  };
  const resizeHost = document.createElement("div");
  const resizing = mountNodeTable(resizeHost, async () => ({
    status: "ready",
    node: object([], 1),
    children: [{ segment: "value", node: array([array([scalar("host")])]) }],
  }));
  await resizing.ready;
  assert.equal(observed.length, 1);
  assert.equal(observed[0].target, resizeHost);
  const rows = resizeHost.lastChild.firstChild.lastChild;
  const resizeToggle = branchButton(rows.firstChild);
  const previewText = resizeToggle.firstChild;
  const previewCount = resizeToggle.childNodes[1];
  assert.equal(previewCount.hidden, true);
  previewText.scrollWidth = 140;
  previewText.clientWidth = 50;
  observed[0].callback();
  await new Promise(setImmediate);
  assert.equal(previewCount.hidden, false);
  assert.ok(visibleText(resizeToggle).endsWith("(1 item)"));
  previewText.clientWidth = 180;
  observed[0].callback();
  await new Promise(setImmediate);
  assert.equal(previewCount.hidden, true);
  const detachedPreview = branchButton(rows.childNodes[1]).firstChild;
  Object.defineProperty(detachedPreview, "clientWidth", {
    get() {
      assert.fail("A collapsed branch must leave the measured previews");
    },
  });
  resizeToggle.listeners.get("click")();
  await new Promise(setImmediate);
  resizing.dispose();
  assert.equal(observed[0].disconnected, true);
  Object.defineProperty(previewText, "clientWidth", {
    get() {
      assert.fail("A disposed table must not measure its old rows");
    },
  });
  observed[0].callback();
  await new Promise(setImmediate);
  delete document.defaultView;
  const host = document.createElement("div");
  const root = { kind: "object", child_count: 2 };
  const list = { kind: "array", child_count: 1 };
  const mapping = { kind: "object", child_count: 2 };
  const number = { kind: "number", value: "9007199254740993" };
  const positions = [];
  const selections = [];
  let finish;
  const mounted = mountNodeTable(
    host,
    ({ path, offset }, signal, depth) => {
      positions.push({ path, offset, depth });
      if (path.length) {
        assert.deepEqual(path, ["0", 0, "record"]);
        return {
          status: "ready",
          node: mapping,
          children: [{ segment: offset ? "last" : "id", node: number }],
          next_offset: offset ? null : 1,
        };
      }
      if (offset) {
        return new Promise((resolve) => {
          finish = () => {
            assert.equal(signal.aborted, true);
            resolve({ status: "ready", node: { kind: "string", value: "obsolete" } });
          };
        });
      }
      const preview = {
        kind: "object",
        child_count: 1,
        children: [{ segment: "record", node: mapping }],
      };
      const array = { ...list, children: [{ segment: 0, node: preview }] };
      return {
        status: "ready",
        node: root,
        children: [
          { segment: "0", node: array },
          { segment: "keep", node: { kind: "string", value: "sibling" } },
        ],
        next_offset: 1,
      };
    },
    { onSelect: ({ path }) => selections.push(path) },
  );
  function findButton(label) {
    function seek(node) {
      if (node.localName === "button" && node.textContent === label) {
        return node;
      }
      return node.childNodes?.map(seek).find(Boolean);
    }
    return seek(host);
  }
  function click(label) {
    const item = findButton(label);
    assert.ok(item, label);
    item.listeners.get("click")();
    return new Promise(setImmediate);
  }
  await mounted.ready;
  const grid = host.lastChild.firstChild;
  const sibling = grid.lastChild.lastChild;
  const branch = branchButton(
    grid.lastChild.childNodes.find((row) => row.firstChild?.textContent === "record"),
  );
  const rootText = visibleText(host.lastChild);
  assert.equal(branch.getAttribute("aria-expanded"), "false");
  async function toggleBranch() {
    branch.focus();
    branch.listeners.get("click")();
    await new Promise(setImmediate);
  }
  await toggleBranch();
  const nested = visibleText(host.lastChild);
  assert.ok(nested.includes("id9007199254740993"));
  assert.equal(branch.getAttribute("aria-expanded"), "true");
  assert.equal(host.lastChild.firstChild, grid);
  assert.equal(grid.lastChild.lastChild, sibling);
  assert.equal(document.activeElement, branch);
  await toggleBranch();
  assert.equal(visibleText(host.lastChild), rootText);
  assert.equal(branch.getAttribute("aria-expanded"), "false");
  await toggleBranch();
  assert.equal(visibleText(host.lastChild), nested);
  assert.equal(positions.length, 2);
  await click("More");
  const paged = visibleText(host.lastChild);
  assert.ok(paged.includes("last9007199254740993"));
  assert.equal(grid.lastChild.lastChild, sibling);
  await click("Next page");
  mounted.dispose();
  finish();
  await new Promise(setImmediate);
  assert.ok(!host.textContent.includes("obsolete"));
  const documents = mountNodeTable(host, async ({ document }) => ({
    status: "ready",
    document_count: 2,
    node:
      document === 0
        ? { kind: "object", child_count: 0 }
        : { kind: "string", value: "", child_count: 0 },
  }));
  await documents.ready;
  assert.ok(host.textContent.includes("Empty mapping"));
  const picker = host.firstChild.firstChild;
  picker.value = "1";
  picker.listeners.get("change")();
  await new Promise(setImmediate);
  assert.ok(host.textContent.includes('Value""'));
  documents.dispose();

  let recordDisposed = false;
  const recordGrid = mountNodeTable(
    host,
    async () => ({ status: "too_large", record_table: true }),
    {
      copyRow: async () => {
        assert.fail("The oversized projection is unable to read the row");
      },
      async mountRecords(container, createRowCopy) {
        assert.equal(createRowCopy, undefined);
        container.textContent = "Record grid";
        return {
          dispose() {
            recordDisposed = true;
          },
        };
      },
    },
  );
  await recordGrid.ready;
  assert.ok(host.textContent.includes("Record grid"));
  recordGrid.dispose();
  assert.equal(recordDisposed, true);
  const continuation = await testContinuation(mountNodeTable);
  const inlineCopy = await testInlineCopy(mountNodeTable);
  console.log(
    JSON.stringify(
      { summaries, root: rootText, nested, paged, positions, selections, continuation, inlineCopy },
      null,
      2,
    ),
  );
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
