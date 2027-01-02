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

function branchPart(row, className) {
  return descendants(row, (item) => item.classList?.contains(className))[0];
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
      assert.equal(control.parentNode.lastChild, control, "the icon follows its key or value");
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
      assert.equal(
        descendants(
          incomplete.childNodes[1],
          (item) => item.getAttribute?.("aria-label") === "Copy partial",
        ).length,
        0,
      );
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
      const row = new Element("div");
      row.className = "notice-row partial-notice";
      row.dataset.placement = placement;
      const notice = new Element("div");
      notice.className = "notice";
      notice.append(label);
      const text = new Element("span");
      text.className = "partial-notice-readout";
      text.textContent = readout;
      notice.append(text);
      row.append(notice);
      if (showControl) {
        const button = new Button("button");
        button.className = "metabrowser-load-more";
        button.textContent = "Load more";
        row.append(button);
      }
      this.replaceChildren(row);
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
  const opened = [];
  const mounted = mountNodeTable(host, reader.table, {
    loadMore: reader.loadMore,
    partialNotice,
    openSource: (position) => opened.push(position),
  });
  try {
    await mounted.ready;
    const grid = host.querySelector("table");
    const rows = grid.querySelector("tbody").childNodes;
    const content = host.lastChild;
    const [top, bottom] = host.querySelectorAll("button.metabrowser-load-more");
    assert.ok(top && bottom, "both ends of a preview offer continuation");
    const source = top.parentNode.lastChild;
    assert.equal(source.textContent, "View Source");
    assert.ok(top.parentNode.firstChild.classList.contains("notice"));
    assert.equal(source.parentNode, top.parentNode);
    source.listeners.get("click")();
    assert.deepEqual(opened, [{ document: 0, path: [], offset: 0 }]);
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
    assert.deepEqual(
      requests.map(({ query }) => query.presentation),
      ["values", "values", "values", "values", undefined, undefined, undefined],
    );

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

async function testPagination(mountNodeTable, host, { scalar, array, object, visibleText }) {
  const { createStructuredPageReader } = await import(
    "../../src/metabrowser/static/structured-page-reader.js"
  );
  const roles = ["host", "editor", "author", "reviewer", "reader", "guest"];
  const record = object(
    Array.from({ length: 270 }, (_, index) => [
      index ? `field-${index + 1}` : "id",
      index === 1
        ? { kind: "object", child_count: 1 }
        : scalar(index ? String(index) : "9007199254740993", "number"),
    ]),
  );
  // The wire budget holds 16 root rows, 82 immediate children and two grandchildren.
  // In round-robin order those last slots go to "record" and the first reader.
  const settings = Array.from({ length: 80 }, (_, i) => scalar(`option-${i + 1}`));
  const root = object([
    ["0", array([object([["record", { kind: "object", child_count: record.child_count }]])])],
    [
      "access",
      object([
        [
          "readers",
          {
            ...array([scalar(roles[0])], roles.length),
            preview: "[host, editor, author, reviewer, reader, guest]",
          },
        ],
      ]),
    ],
    ["options", array(settings)],
    ...Array.from({ length: 12 }, (_, i) => [`setting-${i + 1}`, scalar(i)]),
    ["keep", scalar("sibling")],
    ["last", scalar("final root entry")],
    ...Array.from({ length: 253 }, (_, i) => [`root-${i + 18}`, scalar(i)]),
  ]);
  const readers = array(roles.map((role) => scalar(role)));
  const recordPath = ["0", 0, "record"];
  const requests = [];
  const selections = [];
  const continuations = new Set();
  let pause = false;
  let finish;
  let failNextRecordPage = true;
  let failChunk = true;
  let repeatedOffset = true;
  let rejectPage;
  const reader = createStructuredPageReader(async (_plugin, _route, query, { signal }) => {
    const { offset, depth, limit } = query;
    const path = JSON.parse(query.node);
    requests.push({ path, offset, depth, limit });
    assert.equal(query.mtime_hash, requests.length === 1 ? undefined : "fixture-version");
    assert.equal(depth, path.length ? 1 : 3);
    assert.ok(limit > 0 && limit <= 100);
    assert.equal(query.presentation, "values");
    let collection = root;
    if (path.length) {
      if (path[0] === "access") {
        assert.deepEqual(path, ["access", "readers"]);
        collection = readers;
      } else if (path.at(-1) === "field-2") {
        assert.deepEqual(path, [...recordPath, "field-2"]);
        collection = object([["source", scalar("nested value")]]);
      } else if (path[0] === "options") {
        collection = array(settings);
      } else {
        assert.deepEqual(path, recordPath);
        collection = record;
        if (offset === 16 && failNextRecordPage) {
          failNextRecordPage = false;
          return new Promise((_resolve, reject) => {
            rejectPage = reject;
          });
        }
        if (offset === 228 && failChunk) {
          failChunk = false;
          return new Promise((_resolve, reject) => {
            rejectPage = reject;
          });
        }
      }
    }
    if (pause) {
      return new Promise((resolve) => {
        finish = () => {
          assert.equal(signal.aborted, true);
          resolve({ status: "ready", node: scalar("obsolete") });
        };
      });
    }
    const { kind, child_count, children } = collection;
    let nextOffset = offset + limit < child_count ? offset + limit : null;
    if (path[0] === "options" && offset === 16 && repeatedOffset) {
      repeatedOffset = false;
      nextOffset = offset;
    }
    return {
      status: "ready",
      format: "yaml",
      page_limit: 100,
      mtime_hash: "fixture-version",
      node: { kind, child_count },
      children: children.slice(offset, offset + limit),
      next_offset: nextOffset,
    };
  }, "settings.yaml");
  const mounted = mountNodeTable(host, reader.table, {
    onSelect: ({ path }) => selections.push(path),
  });
  const grid = () => descendants(host, (item) => item.localName === "table")[0];
  const valueRows = () =>
    grid().lastChild.childNodes.filter((row) => row.firstChild?.scope === "row");
  const keys = (rows) => rows.map((row) => row.firstChild.textContent);
  const byKey = (key) => valueRows().find((row) => row.firstChild.textContent === key);
  const pageButton = (label) =>
    descendants(
      host,
      (item) => item.localName === "button" && item.getAttribute("aria-label") === label,
    )[0];
  const between = (start, end) => {
    const rows = valueRows();
    return rows.slice(rows.indexOf(start) + 1, rows.indexOf(end));
  };
  async function activate(button) {
    assert.equal(button?.localName, "button");
    assert.equal(button.type, "button");
    button.focus();
    button.listeners.get("click")();
    await new Promise(setImmediate);
  }
  function nextButton(label, precedingValue) {
    const button = pageButton(label);
    assert.equal(visibleText(button), "More…");
    const marker = button.parentNode.firstChild;
    assert.equal(visibleText(marker), "…");
    assert.equal(marker.getAttribute("aria-hidden"), "true");
    continuations.add(
      `${visibleText(marker)} ${visibleText(button)} (${button.getAttribute("aria-label")})`,
    );
    const continuation = button.closest("tr");
    assert.equal(
      branchPart(continuation, "structured-row-content").style.paddingInlineStart,
      branchPart(precedingValue, "structured-row-content").style.paddingInlineStart,
    );
    assert.equal(precedingValue.nextElementSibling, continuation);
    return button;
  }

  await mounted.ready;
  const firstGrid = grid();
  const sibling = byKey("keep");
  const recordRow = byKey("record");
  const afterRecord = byKey("access");
  const readersRow = byKey("readers");
  const afterReaders = byKey("options");
  const readersToggle = branchButton(readersRow);
  assert.equal(readersToggle.getAttribute("aria-expanded"), "false");
  const readersPreview = "[host, editor, author, reviewer, reader, guest]";
  assert.equal(
    readersToggle.getAttribute("aria-label"),
    `Expand readers: ${readersPreview} (6 items)`,
  );
  assert.equal(visibleText(branchPart(readersRow, "structured-branch-preview")), readersPreview);
  assert.equal(visibleText(branchPart(readersRow, "structured-branch-count")), "(6 items)");
  assert.deepEqual(between(readersRow, afterReaders), []);
  assert.equal(branchButton(afterReaders).getAttribute("aria-expanded"), "true");
  assert.equal(branchPart(afterReaders, "structured-branch-preview").hidden, true);
  assert.deepEqual(
    keys(between(afterReaders, byKey("setting-1"))),
    settings.slice(0, 16).map((_, i) => String(i)),
    "a supplied first page opens automatically and stops at 16",
  );
  assert.ok(pageButton("More… in options"));
  assert.equal(requests.length, 1, "automatic expansion stays within the initial projection");
  await activate(readersToggle);
  assert.equal(readersToggle.getAttribute("aria-expanded"), "true");
  assert.equal(readersToggle.getAttribute("aria-label"), "Collapse readers: (6 items)");
  assert.equal(branchPart(readersRow, "structured-branch-preview").hidden, true);
  assert.equal(readersToggle.getAttribute("data-tip-text"), null);
  assert.equal(document.activeElement, readersToggle);
  const roleRows = between(readersRow, afterReaders);
  const roleValues = roleRows.map((row) => visibleText(row.lastChild));
  assert.deepEqual(
    keys(roleRows),
    roles.map((_, i) => String(i)),
  );
  assert.deepEqual(roleValues, roles);
  assert.equal(pageButton("More… in readers"), undefined);
  assert.equal(requests.length, 2, "one shallow read opens all six children");

  const opener = branchButton(recordRow);
  assert.equal(opener.getAttribute("aria-expanded"), "false");
  await activate(opener);
  assert.equal(opener.getAttribute("aria-expanded"), "true");
  assert.equal(document.activeElement, opener);
  const first = keys(between(recordRow, afterRecord));
  assert.equal(visibleText(byKey("id").lastChild), "9007199254740993");
  assert.equal(first.length, 16);
  await activate(opener);
  assert.deepEqual(between(recordRow, afterRecord), []);
  await activate(opener);
  assert.deepEqual(keys(between(recordRow, afterRecord)), first);
  assert.equal(requests.length, 3, "reopening a previously loaded page reuses it");
  const nestedToggle = branchButton(byKey("field-2"));
  await activate(nestedToggle);
  const nestedValue = byKey("source");
  assert.equal(visibleText(nestedValue.lastChild), "nested value");
  const retainedRows = between(recordRow, afterRecord);
  function assertRetainedPage() {
    const currentRows = between(recordRow, afterRecord);
    assert.ok(retainedRows.every((row, index) => row === currentRows[index]));
    assert.equal(nestedToggle.getAttribute("aria-expanded"), "true");
    assert.equal(byKey("source"), nestedValue);
  }
  const firstMore = nextButton("More… in record", byKey(first.at(-1)));
  await activate(firstMore);
  assertRetainedPage();
  assert.equal(document.activeElement, firstMore);
  assert.equal(firstMore.getAttribute("aria-disabled"), "true");
  const pendingRequests = requests.length;
  await activate(firstMore);
  assert.equal(requests.length, pendingRequests, "a pending continuation cannot be duplicated");
  nestedToggle.focus();
  rejectPage(new Error("Temporary read failure"));
  await new Promise(setImmediate);
  assertRetainedPage();
  assert.equal(document.activeElement, nestedToggle);
  const retryMessage = descendants(host, (item) => item.getAttribute?.("role") === "status")
    .map((item) => visibleText(item))
    .find((message) => message.includes("could not be loaded"));
  assert.ok(retryMessage);
  await activate(nextButton("More… in record", byKey(first.at(-1))));
  assert.equal(document.activeElement, firstMore);
  assertRetainedPage();
  assert.ok(!visibleText(host).includes(retryMessage));
  const recordKeys = () => keys(between(recordRow, afterRecord)).filter((key) => key !== "source");
  const recordCounts = [16, recordKeys().length];
  for (const expected of [64, 128]) {
    await activate(nextButton("More… in record", byKey(recordKeys().at(-1))));
    assert.equal(recordKeys().length, expected);
    recordCounts.push(expected);
    assertRetainedPage();
  }
  const beforeChunks = [...between(recordRow, afterRecord)];
  await activate(nextButton("More… in record", byKey("field-128")));
  assert.deepEqual(
    between(recordRow, afterRecord),
    beforeChunks,
    "the first 100 rows of a logical 128-row addition stay staged",
  );
  nestedToggle.focus();
  rejectPage(new Error("Second chunk failed"));
  await new Promise(setImmediate);
  assert.deepEqual(between(recordRow, afterRecord), beforeChunks);
  assert.equal(document.activeElement, nestedToggle);
  await activate(nextButton("More… in record", byKey("field-128")));
  assert.equal(recordKeys().length, 256);
  recordCounts.push(256);
  assertRetainedPage();
  await activate(nextButton("More… in record", byKey("field-256")));
  recordCounts.push(recordKeys().length);
  assert.deepEqual(
    recordKeys(),
    record.children.map(({ segment }) => segment),
  );
  assert.equal(pageButton("More… in record"), undefined);
  assert.equal(document.activeElement, opener, "exhaustion returns focus to its branch opener");
  assertRetainedPage();
  assert.equal(firstGrid, grid());
  assert.equal(byKey("keep"), sibling);
  assert.deepEqual(
    between(readersRow, afterReaders),
    roleRows,
    "paging preserves the other open branch's rows",
  );

  const rootRows = () =>
    valueRows().filter(
      (row) => !branchPart(row, "structured-row-content").style.paddingInlineStart,
    );
  const firstRootRows = [...rootRows()];
  const rootCounts = [firstRootRows.length];
  for (const expected of [32, 64, 128, 256, 270]) {
    await activate(nextButton("More… values", rootRows().at(-1)));
    assert.equal(rootRows().length, expected);
    rootCounts.push(expected);
    assert.ok(firstRootRows.every((row, index) => row === rootRows()[index]));
    assertRetainedPage();
  }
  assert.deepEqual(
    keys(rootRows()),
    root.children.map(({ segment }) => segment),
  );
  assert.equal(firstGrid, grid());
  assert.equal(document.activeElement, firstGrid);
  assert.equal(pageButton("More… values"), undefined);
  assert.ok(!visibleText(host).includes("Previous page"));
  assert.deepEqual(between(readersRow, afterReaders), roleRows);

  const optionsRows = () => between(afterReaders, byKey("setting-1"));
  const originalOptions = [...optionsRows()];
  const optionMore = nextButton("More… in options", originalOptions.at(-1));
  const beforeRepeated = requests.length;
  await activate(optionMore);
  assert.equal(requests.length, beforeRepeated + 1, "a repeated cursor stops after one read");
  assert.deepEqual(optionsRows(), originalOptions, "a malformed page never appends rows");
  await activate(optionMore);
  assert.equal(optionsRows().length, 32);
  assert.ok(originalOptions.every((row, index) => row === optionsRows()[index]));
  pause = true;
  const beforeDispose = [...optionsRows()];
  await activate(nextButton("More… in options", optionsRows().at(-1)));
  mounted.dispose();
  finish();
  await new Promise(setImmediate);
  assert.ok(!host.textContent.includes("obsolete"));
  assert.deepEqual(optionsRows(), beforeDispose);

  // A document selection owns a new lifetime; a late continuation cannot append to it.
  const switchingHost = document.createElement("div");
  let resolveOld;
  let oldSignal;
  const switching = mountNodeTable(switchingHost, async ({ document: index, offset }, signal) => {
    if (offset) {
      oldSignal = signal;
      return new Promise((resolve) => {
        resolveOld = resolve;
      });
    }
    return {
      status: "ready",
      document_count: 2,
      page_limit: 100,
      node: { kind: "object", child_count: index ? 1 : 17 },
      children: index
        ? [{ segment: "new document", node: scalar("current") }]
        : root.children.slice(0, 16),
      next_offset: index ? null : 16,
    };
  });
  await switching.ready;
  const oldMore = descendants(
    switchingHost,
    (item) => item.getAttribute?.("aria-label") === "More… values",
  )[0];
  await activate(oldMore);
  const picker = descendants(switchingHost, (item) => item.localName === "select")[0];
  picker.value = "1";
  picker.listeners.get("change")();
  await new Promise(setImmediate);
  assert.equal(oldSignal.aborted, true);
  resolveOld({
    status: "ready",
    node: object([]),
    children: [{ segment: "obsolete", node: scalar("late") }],
    next_offset: null,
  });
  await new Promise(setImmediate);
  assert.ok(visibleText(switchingHost).includes("new document"));
  assert.ok(!visibleText(switchingHost).includes("obsolete"));
  switching.dispose();
  return {
    readers: roleValues.join(", "),
    failedPage: `${retryMessage} Expanded rows and focus retained through retry and append.`,
    continuations: [...continuations],
    recordCounts,
    rootCounts,
    chunkFailure:
      "A failed second chunk appends nothing; retry repeats both offsets and preserves nested rows.",
    repeatedOffset: "Rejected after one read; retry uses the same cursor.",
    cancellation: "Disposal and document changes abort and ignore late continuations.",
    requests: requests.map(
      ({ path, offset, depth, limit }) =>
        `${JSON.stringify(path)} offset=${offset} depth=${depth} limit=${limit}`,
    ),
    selections: selections.map((path) => JSON.stringify(path)),
  };
}

// Keep the closing rows mounted as a real transition does, while delayed reads race
// collapse and reopen. Their logical lifetime must end before animation completion.
async function testDisclosureOwnership(mountNodeTable) {
  const previousDocument = global.document;
  const previousElement = global.Element;
  global.Element = FakeElement;
  global.document = {
    createElement: (tag) => new FakeElement(tag),
    createComment: () => new FakeElement("#comment"),
  };
  const scalar = (value) => ({ kind: "string", value, child_count: 0 });
  const children = Array.from({ length: 20 }, (_, index) => ({
    segment: String(index),
    node: scalar(String(index)),
  }));
  children[0].node = { kind: "object", child_count: 1 };
  const group = { kind: "object", child_count: 20, children: children.slice(0, 16) };
  const requests = [];
  const host = document.createElement("div");
  const mounted = mountNodeTable(host, async (position, signal) => {
    if (!position.path.length) {
      return {
        status: "ready",
        node: { kind: "object", child_count: 1 },
        children: [{ segment: "group", node: group }],
      };
    }
    return new Promise((resolve) => requests.push({ position, signal, resolve }));
  });
  try {
    await mounted.ready;
    const outer = branchButton(host);
    const inner = descendants(host, (item) => item.classes?.has("structured-branch-toggle"))[1];
    inner.listeners.get("click")();
    const more = descendants(
      host,
      (item) => item.getAttribute?.("aria-label") === "More… in group",
    )[0];
    more.listeners.get("click")();
    assert.equal(requests.length, 2);
    const body = outer.closest("tbody");
    const outgoing = body.childNodes.filter((item) => item.localName === "tr").slice(1);
    let finish;
    const finished = new Promise((resolve) => {
      finish = resolve;
    });
    outgoing[0].getAnimations = () => [
      { finished: new Promise(() => {}) }, // A loading spinner never finishes.
      { transitionProperty: "grid-template-rows", finished },
    ];
    outgoing[0].firstChild.focus();
    outer.listeners.get("click")();
    assert.equal(outer.getAttribute("aria-expanded"), "false");
    assert.equal(document.activeElement, outer);
    assert.ok(
      requests[0].signal.aborted && !requests[1].signal.aborted,
      "outgoing descendants abort; the opener keeps its own pending page",
    );
    assert.ok(outgoing.every((row) => row.inert && row.getAttribute("aria-hidden") === "true"));
    assert.ok(
      outgoing.every((row) => row.parentNode === body),
      "CSS owns cosmetic exit completion",
    );
    requests[0].resolve({
      status: "ready",
      node: { kind: "object", child_count: 1 },
      children: [{ segment: "stale", node: scalar("retired") }],
    });
    requests[1].resolve({
      status: "ready",
      node: group,
      children: children.slice(16),
      next_offset: null,
    });
    await new Promise(setImmediate);
    assert.equal(outer.getAttribute("aria-expanded"), "false");
    assert.ok(!host.textContent.includes("stale"));
    outer.listeners.get("click")();
    const freshRows = body.childNodes.filter((item) => item.localName === "tr");
    assert.ok(outgoing.every((row) => !row.parentNode));
    assert.ok(freshRows.every((row) => !row.inert && row.getAttribute("aria-hidden") !== "true"));
    assert.equal(freshRows.length, 21, "the opener's page fills its cache while closed");
    assert.equal(requests.length, 2, "reopen uses the cached page without a second read");
    finish();
    await new Promise(setImmediate);
    assert.deepEqual(
      body.childNodes.filter((item) => item.localName === "tr"),
      freshRows,
      "the superseded exit cannot remove reopened rows",
    );
  } finally {
    mounted.dispose();
    global.document = previousDocument;
    global.Element = previousElement;
  }
}

async function main() {
  const { mountNodeTable } = await import("../../src/metabrowser/static/structured-node-table.js");
  global.window = { metabrowser: require("./sdk-ref-fixture.js").refHelpers() };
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
  for (const [node, expected, total, tokens, keys = []] of [
    [array([scalar("host"), scalar("editor")]), '["host", "editor"]', "2 items"],
    [
      object([
        ["a", scalar(1)],
        ["b", array([scalar(true), scalar(null, "null")])],
      ]),
      '{"a": 1, "b": [true, null]}',
      "2 keys",
      [
        [1, 4, "key"],
        [6, 7, "number"],
        [9, 12, "key"],
      ],
      ['"a"', '"b"'],
    ],
    [object([['quote"', scalar("line\nnext")]]), '{"quote\\"": "line\\nnext"}', "1 key"],
    [array([scalar("9007199254740993", "number")]), "[9007199254740993]", "1 item"],
    [array([scalar(1)], 12), "[1, 2, 3, …]", "12 items"],
    [
      object([], 2),
      "{plant: 🌿, shade: yes}",
      "2 keys",
      [
        [1, 6, "key"],
        [8, 9, "string"],
        [11, 16, "key"],
        [18, 21, "string"],
      ],
      ["plant", "shade"],
    ],
  ]) {
    const previewHost = document.createElement("div");
    const preview = mountNodeTable(previewHost, async () => ({
      status: "ready",
      node: object([], 1),
      children: [
        { segment: "value", node: { ...node, preview: expected, preview_tokens: tokens } },
      ],
    }));
    await preview.ready;
    const toggle = branchButton(previewHost);
    const row = toggle.closest("tr");
    const previewText = branchPart(row, "structured-branch-preview");
    const count = branchPart(row, "structured-branch-count");
    const initiallyExpanded = toggle.getAttribute("aria-expanded") === "true";
    assert.equal(previewText.hidden, initiallyExpanded);
    if (initiallyExpanded) {
      toggle.listeners.get("click")();
    }
    assert.equal(previewText.hidden, false);
    assert.equal(visibleText(previewText), expected);
    assert.deepEqual(
      descendants(previewText, (item) => item.classList?.contains("tok-key")).map(visibleText),
      keys,
    );
    assert.equal(visibleText(count), `(${total})`);
    assert.ok(toggle.contains(previewText) && toggle.contains(count));
    assert.ok(toggle.getAttribute("aria-label").includes(total));
    assert.equal(
      toggle.dataset.tipText,
      undefined,
      "the inline preview needs no duplicate tooltip",
    );
    assert.equal(toggle.lastChild.getAttribute("aria-hidden"), "true");
    summaries.push(`${visibleText(previewText)} ${visibleText(count)}`);
    preview.dispose();
  }
  for (const [format, quoted, expected] of [
    ["yaml", false, "hello world"],
    ["yaml", true, '"true"'],
    ["json", false, '"hello world"'],
  ]) {
    const host = document.createElement("div");
    const mount = mountNodeTable(host, async () => ({
      status: "ready",
      format,
      node: { ...scalar(quoted ? "true" : "hello world"), quoted },
    }));
    await mount.ready;
    const cells = descendants(host, (item) => item.localName === "td");
    assert.deepEqual(cells.map(visibleText), [expected]);
    mount.dispose();
  }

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
  assert.ok(notice.firstChild.textContent.includes("first complete YAML values"));
  assert.equal(notice.lastChild.textContent, "View Source");
  notice.lastChild.listeners.get("click")();
  assert.deepEqual(positionsOpened, [{ document: 0, path: [], offset: 0 }]);
  const previewRows = previewHost.lastChild.lastChild.lastChild.childNodes;
  const parent = previewRows[0];
  assert.ok(parent.childNodes[1].textContent.includes("at least 1 key"));
  assert.ok(!/\\ud[89ab][0-9a-f]{2}/i.test(parent.childNodes[1].textContent));
  assert.equal(parent.childNodes.length, 2);
  assert.equal(
    descendants(parent, (item) => item.getAttribute?.("aria-label") === "Copy entries").length,
    0,
  );
  assert.equal(
    branchPart(previewRows[1].childNodes[1], "structured-node-cell").lastChild.getAttribute(
      "aria-label",
    ),
    "Copy value",
  );
  preview.dispose();

  const host = document.createElement("div");
  const pagination = await testPagination(mountNodeTable, host, {
    scalar,
    array,
    object,
    visibleText,
  });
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
  async function testWrappedSubtables(mountNodeTable) {
    const previousDocument = global.document;
    global.document = {
      createElement: (tag) => new FakeElement(tag),
      createComment: () => new FakeElement("#comment"),
    };
    const scalar = (value, kind = typeof value) => ({ kind, value, child_count: 0 });
    const itemRows = Array.from({ length: 7 }, (_, idx) => ({
      segment: idx,
      node: {
        kind: "object",
        child_count: idx % 2 === 0 ? 3 : 2,
        children: [
          { segment: "id", node: scalar(String(idx + 1), "number") },
          { segment: "name", node: scalar(`User ${idx + 1}`) },
          ...(idx % 2 === 0 ? [{ segment: "role", node: scalar("eng") }] : []),
        ],
      },
    }));
    const companyShells = [
      { segment: 0, node: { kind: "object", child_count: 2 } },
      { segment: 1, node: { kind: "object", child_count: 2 } },
    ];
    const companyLoaded = [
      {
        segment: 0,
        node: {
          kind: "object",
          child_count: 2,
          children: [
            { segment: "company", node: scalar("Acme") },
            { segment: "seats", node: scalar("10", "number") },
          ],
        },
      },
      {
        segment: 1,
        node: {
          kind: "object",
          child_count: 2,
          children: [
            { segment: "company", node: scalar("Beta") },
            { segment: "seats", node: scalar("25", "number") },
          ],
        },
      },
    ];
    const opened = [];
    const reads = [];
    const host = document.createElement("div");
    const mounted = mountNodeTable(
      host,
      async (pos, _signal, depth) => {
        reads.push({ path: pos.path, depth });
        if (!pos.path.length) {
          return {
            status: "ready",
            format: "json",
            document_count: 1,
            record_table: false,
            record_tables: [
              {
                pointer: "/items",
                label: "items",
                row_count: 7,
                columns: ["id", "name", "role"],
              },
              {
                pointer: "/roster/companies",
                label: "roster / companies",
                row_count: 2,
                columns: ["company", "seats"],
              },
            ],
            node: { kind: "object", child_count: 2 },
            children: [
              {
                segment: "items",
                node: {
                  kind: "array",
                  child_count: 7,
                  record_table_pointer: "/items",
                  record_table_columns: ["id", "name", "role"],
                  children: itemRows,
                },
              },
              {
                segment: "roster",
                node: {
                  kind: "object",
                  child_count: 1,
                  children: [
                    {
                      segment: "companies",
                      node: {
                        kind: "array",
                        child_count: 2,
                        record_table_pointer: "/roster/companies",
                        record_table_columns: ["company", "seats"],
                        children: companyShells,
                      },
                    },
                  ],
                },
              },
            ],
          };
        }
        assert.deepEqual(pos.path, ["roster", "companies"]);
        assert.equal(depth, 2, "expanding a wrapped table requests depth 2 for cell values");
        return {
          status: "ready",
          format: "json",
          node: {
            kind: "array",
            child_count: 2,
            record_table_pointer: "/roster/companies",
            record_table_columns: ["company", "seats"],
          },
          children: companyLoaded,
          next_offset: null,
        };
      },
      {
        openRecordTable: (pointer) => opened.push(pointer),
        recordTableHref: (pointer) => `/view/envelope.json?table=${encodeURIComponent(pointer)}`,
      },
    );
    try {
      await mounted.ready;
      // Root embedded-tables strip has both table chips with hrefs and click actions.
      const chips = descendants(host, (item) =>
        item.classList?.contains("structured-record-table-chip"),
      );
      assert.equal(chips.length, 2);
      assert.equal(chips[0].href, "/view/envelope.json?table=%2Fitems");
      chips[0].listeners.get("click")();
      assert.deepEqual(opened, ["/items"]);

      // 1-level wrapped list with depth-3 fields opens directly as a 5-row compact sub-table.
      const subtables = descendants(host, (item) =>
        item.classList?.contains("structured-subtable"),
      );
      assert.equal(subtables.length, 1);
      const subHeaders = descendants(subtables[0], (item) => item.localName === "th").map(
        (th) => th.textContent,
      );
      assert.deepEqual(subHeaders, ["id", "name", "role"]);
      const subBodyRows = subtables[0].lastChild.childNodes;
      assert.equal(subBodyRows.length, 5, "compact sub-table caps preview rows at 5");
      assert.ok(host.textContent.includes("Showing 5 of 7 rows"));
      // Absent field renders em-dash marker.
      assert.equal(subBodyRows[1].childNodes[2].textContent, "—");

      // Toggle to raw items and back to compact table.
      const showItems = descendants(
        host,
        (item) => item.localName === "button" && item.textContent === "Show items",
      )[0];
      assert.ok(showItems);
      showItems.listeners.get("click")();
      assert.equal(
        descendants(host, (item) => item.classList?.contains("structured-subtable")).length,
        0,
      );
      const compactBtn = descendants(
        host,
        (item) => item.localName === "button" && item.textContent === "Compact table",
      )[0];
      assert.ok(compactBtn);
      compactBtn.listeners.get("click")();
      assert.equal(
        descendants(host, (item) => item.classList?.contains("structured-subtable")).length,
        1,
      );

      // 2-level wrapped list did NOT fetch automatically on mount; expanding loads depth=2.
      assert.equal(reads.length, 1);
      const companiesRow = descendants(
        host,
        (item) => item.localName === "tr" && item.firstChild?.textContent === "companies",
      )[0];
      const companiesToggle = branchButton(companiesRow);
      assert.equal(companiesToggle.getAttribute("aria-expanded"), "false");
      companiesToggle.listeners.get("click")();
      await new Promise(setImmediate);
      assert.equal(reads.length, 2);
      assert.equal(
        descendants(host, (item) => item.classList?.contains("structured-subtable")).length,
        2,
      );
      assert.ok(host.textContent.includes("Acme"));

      // Multi-document YAML record table omits row copy helper because positions span documents.
      const multiHost = document.createElement("div");
      let sawCopyHelper = "unset";
      const multiMount = mountNodeTable(
        multiHost,
        async () => ({
          status: "ready",
          document_count: 2,
          record_table: true,
          node: { kind: "object", child_count: 1 },
        }),
        {
          copyRow: async () => "unused",
          async mountRecords(_container, createRowCopy) {
            sawCopyHelper = createRowCopy;
            return { dispose() {} };
          },
        },
      );
      await multiMount.ready;
      assert.equal(sawCopyHelper, undefined);
      multiMount.dispose();

      // Truncated inline preview rows must not render unloaded fields as absent ("—"):
      // initial rows missing loaded fields defer to a depth-2 fetch on expand, and any row
      // still trimmed after depth-2 renders "…" rather than "—".
      const partialReads = [];
      const partialHost = document.createElement("div");
      const partialMount = mountNodeTable(partialHost, async (pos, _signal, depth) => {
        partialReads.push({ path: pos.path, depth });
        if (!pos.path.length) {
          return {
            status: "ready",
            format: "json",
            document_count: 1,
            node: { kind: "object", child_count: 1 },
            children: [
              {
                segment: "wide",
                node: {
                  kind: "array",
                  child_count: 2,
                  record_table_pointer: "/wide",
                  record_table_columns: ["a", "b", "c"],
                  children: [
                    {
                      segment: 0,
                      node: {
                        kind: "object",
                        child_count: 3,
                        children: [{ segment: "a", node: scalar("1", "number") }],
                      },
                    },
                    {
                      segment: 1,
                      node: {
                        kind: "object",
                        child_count: 3,
                        children: [{ segment: "a", node: scalar("2", "number") }],
                      },
                    },
                  ],
                },
              },
            ],
          };
        }
        return {
          status: "ready",
          format: "json",
          node: {
            kind: "array",
            child_count: 2,
            record_table_pointer: "/wide",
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
        };
      });
      await partialMount.ready;
      assert.equal(
        descendants(partialHost, (item) => item.classList?.contains("structured-subtable")).length,
        0,
        "partially loaded initial inline rows must not draw a subtable with fabricated absent cells",
      );
      const wideRow = descendants(
        partialHost,
        (item) => item.localName === "tr" && item.firstChild?.textContent === "wide",
      )[0];
      branchButton(wideRow).listeners.get("click")();
      await new Promise(setImmediate);
      assert.equal(partialReads.length, 2);
      assert.equal(partialReads[1].depth, 2);
      const wideSub = descendants(partialHost, (item) =>
        item.classList?.contains("structured-subtable"),
      )[0];
      assert.ok(wideSub);
      const wideBodyRows = wideSub.lastChild.childNodes;
      assert.equal(
        wideBodyRows[0].childNodes[2].textContent,
        "…",
        "unloaded field on a trimmed wide row renders ellipsis rather than absent dash",
      );
      assert.equal(
        wideBodyRows[1].childNodes[2].textContent,
        "—",
        "truly absent field on a completely loaded row still renders absent dash",
      );
      partialMount.dispose();

      // Clicking Show items then More… keeps items contiguous (Compact table stays above
      // items rather than stranded mid-array) and requests depth=1 on continuation.
      const pagingReads = [];
      const pagingHost = document.createElement("div");
      const makeRows = (start, count) =>
        Array.from({ length: count }, (_, idx) => ({
          segment: start + idx,
          node: {
            kind: "object",
            child_count: 1,
            children: [{ segment: "id", node: scalar(String(start + idx), "number") }],
          },
        }));
      const pagingMount = mountNodeTable(pagingHost, async (pos, _signal, depth) => {
        pagingReads.push({ path: pos.path, offset: pos.offset, depth });
        if (!pos.path.length) {
          return {
            status: "ready",
            format: "json",
            document_count: 1,
            node: { kind: "object", child_count: 1 },
            children: [
              {
                segment: "rows",
                node: {
                  kind: "array",
                  child_count: 20,
                  record_table_pointer: "/rows",
                  record_table_columns: ["id"],
                  children: makeRows(0, 16),
                },
              },
            ],
          };
        }
        return {
          status: "ready",
          format: "json",
          node: {
            kind: "array",
            child_count: 20,
            record_table_pointer: "/rows",
            record_table_columns: ["id"],
          },
          children: makeRows(16, 4),
          next_offset: null,
        };
      });
      await pagingMount.ready;
      const showItemsBtn = descendants(
        pagingHost,
        (item) => item.localName === "button" && item.textContent === "Show items",
      )[0];
      assert.ok(showItemsBtn);
      showItemsBtn.listeners.get("click")();
      const moreBtn = descendants(
        pagingHost,
        (item) => item.localName === "button" && item.textContent === "More…",
      )[0];
      assert.ok(moreBtn);
      moreBtn.listeners.get("click")();
      await new Promise(setImmediate);
      assert.equal(pagingReads.at(-1).depth, 1, "Show items More… continuation uses depth 1");
      const tbodyRows = descendants(pagingHost, (item) => item.localName === "tbody")[0].childNodes;
      const itemIndices = [];
      let compactIdx = -1;
      tbodyRows.forEach((tr, idx) => {
        if (tr.localName !== "tr") {
          return;
        }
        const text = tr.textContent;
        if (text.includes("Compact table")) {
          compactIdx = idx;
        } else if (tr.firstChild?.localName === "th") {
          const key = tr.firstChild.firstChild?.textContent?.replace("Copy index", "").trim();
          if (/^\d+$/.test(key ?? "")) {
            itemIndices.push({ idx, key: Number(key) });
          }
        }
      });
      assert.equal(itemIndices.length, 20);
      assert.deepEqual(
        itemIndices.map((item) => item.key),
        Array.from({ length: 20 }, (_, i) => i),
      );
      assert.ok(
        compactIdx > 0 && compactIdx < itemIndices[0].idx,
        "Compact table control must appear before item 0, never stranded between items 15 and 16",
      );
      for (let idx = itemIndices[15].idx + 1; idx < itemIndices[16].idx; idx += 1) {
        const node = tbodyRows[idx];
        assert.ok(
          !node.textContent?.includes("Compact table"),
          "Compact table must not be stranded between item 15 and item 16",
        );
      }
      pagingMount.dispose();

      // Root-array record table (e.g. embedded excerpt with record_table_pointer/columns)
      // renders directly as `.structured-subtable` without an outer Index/Value header,
      // exposes Open as table when supplied, and toggles cleanly with Show items / Compact table.
      const rootSubOpened = [];
      const rootSubHost = document.createElement("div");
      const rootSubMount = mountNodeTable(
        rootSubHost,
        async () => ({
          status: "ready",
          format: "json",
          document_count: 1,
          node: {
            kind: "array",
            child_count: 7,
            record_table_pointer: "",
            record_table_columns: ["id", "name", "role"],
          },
          children: itemRows,
          next_offset: null,
        }),
        {
          openRecordTable: (pointer) => rootSubOpened.push(pointer),
          recordTableHref: (pointer) =>
            pointer ? `/view/items.json?table=${encodeURIComponent(pointer)}` : "/view/items.json",
        },
      );
      await rootSubMount.ready;
      const rootSubtables = descendants(rootSubHost, (item) =>
        item.classList?.contains("structured-subtable"),
      );
      assert.equal(rootSubtables.length, 1);
      assert.equal(
        descendants(rootSubHost, (item) => item.classList?.contains("structured-node-grid")).length,
        0,
      );
      assert.deepEqual(
        descendants(rootSubtables[0], (item) => item.localName === "th").map(
          (th) => th.textContent,
        ),
        ["id", "name", "role"],
      );
      assert.equal(rootSubtables[0].lastChild.childNodes.length, 5);
      assert.ok(rootSubHost.textContent.includes("Showing 5 of 7 rows"));
      const rootOpenLink = descendants(rootSubHost, (item) =>
        item.classList?.contains("structured-open-table-link"),
      )[0];
      assert.ok(rootOpenLink);
      assert.equal(rootOpenLink.href, "/view/items.json");
      rootOpenLink.listeners.get("click")();
      assert.deepEqual(rootSubOpened, [""]);
      descendants(
        rootSubHost,
        (item) => item.localName === "button" && item.textContent === "Show items",
      )[0].listeners.get("click")();
      assert.equal(
        descendants(rootSubHost, (item) => item.classList?.contains("structured-subtable")).length,
        0,
      );
      assert.equal(
        descendants(rootSubHost, (item) => item.classList?.contains("structured-node-grid")).length,
        1,
      );
      descendants(
        rootSubHost,
        (item) => item.localName === "button" && item.textContent === "Compact table",
      )[0].listeners.get("click")();
      assert.equal(
        descendants(rootSubHost, (item) => item.classList?.contains("structured-subtable")).length,
        1,
      );
      rootSubMount.dispose();
    } finally {
      mounted.dispose();
      global.document = previousDocument;
    }
  }

  const continuation = await testContinuation(mountNodeTable);
  const inlineCopy = await testInlineCopy(mountNodeTable);
  await testDisclosureOwnership(mountNodeTable);
  await testWrappedSubtables(mountNodeTable);
  console.log(JSON.stringify({ summaries, pagination, continuation, inlineCopy }, null, 2));
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
