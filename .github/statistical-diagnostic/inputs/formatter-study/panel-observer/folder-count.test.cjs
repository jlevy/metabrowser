"use strict";

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const test = require("node:test");
const vm = require("node:vm");
const { observerSource, receiptKey, validateFolderCount } = require("./folder-count.cjs");

function page(path = "", observedUrl) {
  const nonce = "2f74fba787df4616b40c91e1dcbd0ac3";
  const url = `http://127.0.0.1:9031/view/${path === "" ? "" : "g1-ZG9jcw/"}?measurement_run_id=${nonce}`;
  const timeOrigin = 1_796_460_002_456.75;
  const state = {
    now: 0.2,
    pane: false,
    rendered: null,
    route: undefined,
    selected: undefined,
    overview: false,
    metric: "files",
    counts: [],
  };
  let observer;
  class MutationObserver {
    constructor(callback) {
      this.callback = callback;
      observer = this;
    }
    observe(node, options) {
      this.node = node;
      this.options = options;
    }
    disconnect() {
      this.node = null;
    }
  }
  const overview = {
    isConnected: true,
    querySelectorAll(selector) {
      assert.match(selector, /tbody tr td\.file-type-summary-metric-files/);
      return state.metric === "files" ? state.counts : [];
    },
    getBoundingClientRect() {
      assert.fail("The observer must not read layout");
    },
  };
  const pane = {
    isConnected: true,
    getAttribute(name) {
      assert.equal(name, "data-rendered-path");
      return state.rendered;
    },
    querySelector(selector) {
      assert.match(selector, /folder-overview-host.*data-active-view="true"/);
      return state.overview ? overview : null;
    },
  };
  const document = {
    getElementById(id) {
      assert.equal(id, "preview-pane");
      return state.pane ? pane : null;
    },
    querySelector(selector) {
      assert.match(selector, /tree-folder\.selected/);
      return state.selected === undefined ? null : { getAttribute: () => state.selected };
    },
  };
  const window = {
    location: { href: observedUrl ?? url },
    metabrowser: { navigation: { current: () => ({ path: state.route }) } },
  };
  window.top = window;
  vm.runInNewContext(observerSource({ nonce, path, url }), {
    document,
    MutationObserver,
    performance: { timeOrigin, now: () => state.now },
    window,
  });
  function update(next) {
    Object.assign(state, next);
    if (next.url !== undefined) window.location.href = next.url;
    if (observer?.node) observer.callback();
  }
  return {
    update,
    receipt: () => window[receiptKey]?.(),
    result: () => validateFolderCount(window[receiptKey](), {
      nonce,
      path,
      url,
      time_origin_ms: timeOrigin,
      export_after_ms: state.now,
    }),
    observing: () => Boolean(observer?.node),
  };
}

const count = (textContent, isConnected = true) => ({ textContent, isConnected });

test("ignores unloaded or hidden content and records the first connected numeric file count", () => {
  const root = page();
  root.update({ now: 12, pane: true, overview: false, rendered: "", route: "" });
  root.update({ now: 16, counts: [count("166")] });
  assert.equal(root.result().status, "count_not_observed");
  root.update({ now: 22, overview: true, metric: "size" });
  root.update({ now: 24, metric: "files", counts: [count("—"), count("42", false), count("")] });
  assert.equal(root.result().status, "count_not_observed");
  root.update({ now: 81, counts: [count("١٢٬٣٤٥")] });
  assert.deepEqual(root.result(), { status: "count_observed", first_populated_count_ms: 81 });
  assert.equal(root.observing(), false);
  root.update({ now: 90, counts: [count("54")] });
  assert.equal(root.result().first_populated_count_ms, 81);
});

test("requires the same committed, routed, and selected folder before recording", () => {
  const folder = page("docs");
  folder.update({ now: 17, pane: true, overview: true, rendered: "old", route: "docs/", selected: "docs", counts: [count("6")] });
  folder.update({ now: 18, rendered: "docs", selected: "old" });
  folder.update({ now: 19, selected: "docs", route: "docs" });
  assert.equal(folder.result().status, "count_not_observed");
  folder.update({ now: 20, route: "docs/", counts: [count("0")] });
  assert.equal(folder.result().first_populated_count_ms, 20);
});

test("refuses receipts for a different document, input slot, folder, or export window", () => {
  const root = page();
  root.update({ now: 31, pane: true, overview: true, rendered: "", route: "", counts: [count("11")] });
  const receipt = root.receipt();
  const identity = { nonce: receipt.nonce, path: receipt.path, url: receipt.document_url, time_origin_ms: receipt.time_origin_ms, export_after_ms: 31 };
  for (const bad of [
    { nonce: "other" }, { path: "other" }, { time_origin_ms: identity.time_origin_ms + 1 }, { export_after_ms: 30 },
  ]) {
    assert.throws(() => validateFolderCount(receipt, { ...identity, ...bad }));
  }
  assert.throws(() => validateFolderCount({ ...receipt, first_populated_count_ms: -1 }, identity));
  assert.throws(() => validateFolderCount({ ...receipt, nonce: undefined }, { ...identity, nonce: undefined }));
  assert.throws(() => validateFolderCount({ ...receipt, path: undefined }, { ...identity, path: undefined }));
  assert.throws(() => validateFolderCount({ ...receipt, time_origin_ms: 0 }, { ...identity, time_origin_ms: 0 }));
  assert.throws(() => validateFolderCount({ ...receipt, document_url: undefined }, { ...identity, url: undefined }));
  assert.throws(() => validateFolderCount(receipt, {
    ...identity,
    url: `${identity.url}&measurement_run_id=${identity.nonce}`,
  }));
});

test("refuses a different observed document URL and navigation after collecting the mark", () => {
  const other = page("", "http://127.0.0.1:9031/view/");
  assert.equal(other.receipt(), undefined);
  assert.equal(other.observing(), false);
  const root = page();
  root.update({ now: 19, pane: true, overview: true, rendered: "", route: "", counts: [count("11")] });
  assert.equal(root.result().first_populated_count_ms, 19);
  root.update({ now: 21, url: "http://127.0.0.1:9031/view/" });
  assert.throws(() => root.result());
});

test("pinned app commits pane content and emits explicit folder file-count markup", () => {
  const read = (name) => execFileSync("git", ["show", `64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3:${name}`], { encoding: "utf8" });
  const app = read("src/metabrowser/static/app.js");
  const commit = app.indexOf("preview.replaceChildren(...replacementNodes)");
  const bound = app.indexOf('preview.dataset.renderedPath = data.path || ""', commit);
  const painted = app.indexOf('await measureNextPaint("fileNavigation:paintReady"', commit);
  assert(commit >= 0 && commit < bound && bound < painted);
  assert.match(read("src/metabrowser/static/navigation.js"), /canonicalPath = isFolder && logicalPath \? `\$\{logicalPath\}\/` : logicalPath/);
  const manifest = read("src/metabrowser/builtin_plugins/folder/manifest.toml");
  assert.match(manifest, /kind = "folder"\nid = "overview"[\s\S]*?folder-overview-host/);
  assert.match(read("src/metabrowser/builtin_plugins/folder/folder-totals.js"), /file-type-summary-value data-num \$\{displayKind\}/);
});
