// Run the production report-only Code summary against recorded route responses.
// Synthetic cases protect measured-zero semantics and aggregate conservation;
// deferred requests exercise lifecycle races even when a transport ignores abort.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");
const pluginDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/code_analysis");
const recording = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/code-analysis-responses.json"), "utf8"),
);

function* walk(node) {
  for (const child of node.childNodes ?? []) {
    if (child instanceof FakeElement) {
      yield child;
      yield* walk(child);
    }
  }
}
const all = (root, className) => [...walk(root)].filter((node) => node.classes.has(className));
const one = (root, className) => {
  const found = all(root, className);
  assert.equal(found.length, 1, `one .${className}`);
  return found[0];
};

class Element extends FakeElement {
  removeEventListener(type, listener) {
    if (this.listeners.get(type) === listener) {
      this.listeners.delete(type);
    }
  }
  set innerHTML(html) {
    this.replaceChildren();
    for (const match of String(html).matchAll(/<input\b([^>]*)\/?\s*>/g)) {
      const input = new Element("input");
      for (const attr of match[1].matchAll(/([\w-]+)="([^"]*)"/g)) {
        input.setAttribute(attr[1], attr[2]);
      }
      input.checked = /\bchecked\b/.test(match[1]);
      this.append(input);
    }
  }
}

globalThis.document = {
  head: new Element("head"),
  body: new Element("body"),
  createElement: (tag) => new Element(tag),
};
const { metabrowser } = createSdkSandbox({ document: globalThis.document });

function dispatch(target, type) {
  assert.ok(target, `target for ${type}`);
  for (let node = target; node; node = node.parentNode) {
    node.listeners?.get(type)?.({ target, currentTarget: node, preventDefault() {} });
  }
}
function toggle(input, checked) {
  input.checked = checked;
  dispatch(input, "change");
}
async function flush() {
  await new Promise((resolve) => setImmediate(resolve));
}
const clone = (value) => structuredClone(value);

function makeHarness(view, answer = (_params) => recording.report_exclude) {
  const requests = [];
  let listener = null;
  let respond = answer;
  let statusReply = () => recording.status;
  const container = new Element("div");
  globalThis.document.body.append(container);
  const sdk = {
    createLoadingProgress: metabrowser.createLoadingProgress,
    formatInteger: metabrowser.formatInteger,
    filterControls: {
      ...metabrowser.filterControls,
      bind(root, handlers) {
        const onChange = ({ target }) => {
          if (target.dataset.chipCheck) {
            handlers.onToggle(target.dataset.chipCheck, target.checked);
          }
        };
        root.addEventListener("change", onChange);
        return () => root.removeEventListener("change", onChange);
      },
    },
    fileTypes: metabrowser.fileTypes,
    sourceKind: () => "filesystem",
    onInventoryChange(callback) {
      listener = callback;
      return () => {
        listener = null;
      };
    },
    fetchPluginData(plugin, route, params, options) {
      assert.equal(plugin, "code-analysis");
      assert.ok(route === "report" || route === "status", "summary never requests a graph");
      requests.push({ route, params: { ...params }, signal: options?.signal });
      if (route === "status") {
        return Promise.resolve().then(statusReply);
      }
      assert.equal(params.include_files, "0", "summary never requests a per-file slice");
      return Promise.resolve().then(() => respond(params));
    },
  };
  const handle = view.mountCodeAnalysisView(container, { path: "" }, sdk, {
    doc: globalThis.document,
  });
  return {
    container,
    handle,
    requests,
    respond(next) {
      respond = next;
    },
    status(next) {
      statusReply = next;
    },
    inventory() {
      listener?.();
    },
    subscribed() {
      return listener !== null;
    },
    ignored() {
      return [...walk(container)].find((node) => node.dataset.chipCheck === "ca-include-ignored");
    },
  };
}

function snapshot(container) {
  return {
    summary: one(container, "ca-summary-totals").textContent,
    coverage: one(container, "ca-coverage").textContent,
    notes: all(container, "ca-partial-note").map((node) => node.textContent),
    language_rows: [...walk(one(container, "ca-language-table"))]
      .filter((node) => node.dataset.language !== undefined)
      .map((row) => ({
        language: row.dataset.language,
        label: row.childNodes.find((cell) => cell.localName === "th").textContent,
        cells: row.childNodes
          .filter((cell) => cell.localName === "td")
          .map((cell) => cell.textContent),
      })),
    folders: all(container, "ca-folder-row").map((row) => ({
      name: one(row, "ca-folder-name").textContent,
      code: one(row, "ca-folder-code").textContent,
      share: one(row, "ca-folder-share").textContent,
    })),
  };
}
function assertUnavailable(container) {
  for (const className of ["ca-summary", "ca-language-table", "ca-folder-list"]) {
    assert.equal(all(container, className).length, 0, `pending/error clears .${className}`);
  }
}

function exerciseModels(model) {
  const summarize = (report) => model.buildSummaryModel(report, metabrowser.formatInteger);
  const selected = {
    source_files: 3,
    analyzed_files: 2,
    missing_records: 1,
    code_lines: 4,
    comment_lines: 6,
    blank_lines: 1,
    coverage: { analyzed: 2, unsupported: 1 },
  };
  const language = (name, analyzed, code, comment, blank) => ({
    language: name,
    selected: {
      source_files: 1,
      analyzed_files: analyzed,
      missing_records: 1 - analyzed,
      code_lines: code,
      comment_lines: comment,
      blank_lines: blank,
      physical_lines: 9999,
      coverage: { analyzed, unsupported: 1 - analyzed },
    },
  });
  const mixed = {
    status: { complete: false, errors: [{ message: "one unread file" }] },
    views: {
      code: {
        code: {
          selected,
          languages: [
            language("python", 1, 4, 0, 0),
            language("shell", 1, 0, 6, 1),
            language("css", 0, 0, 0, 0),
          ],
        },
      },
    },
  };
  const before = JSON.stringify(mixed);
  const summary = summarize(mixed);
  assert.equal(summary.codeLines, 4);
  assert.equal(summary.commentLines, 6);
  assert.equal(summary.blankLines, 1);
  assert.equal(summary.sourceFiles, 3);
  assert.equal(summary.analyzedFiles, 2);
  assert.equal(summary.unsupportedFiles, 1);
  assert.equal(summary.missingRecords, 1);
  assert.equal(summary.complete, false);
  assert.ok(summary.notes.length > 0, "partial report has a visible qualification");
  const languages = model.buildCodeLanguageRows(mixed, metabrowser.formatInteger);
  assert.equal(languages.rows.find((row) => row.language === "shell").codeLines, 0);
  assert.equal(languages.rows.find((row) => row.language === "css").codeLines, null);
  assert.equal(
    languages.rows
      .filter((row) => row.codeLines !== null)
      .reduce((sum, row) => sum + row.codeLines, 0),
    summary.codeLines,
  );
  assert.equal(JSON.stringify(mixed), before, "projections leave route answers unchanged");

  const withSelected = (counts) => ({
    status: { complete: true },
    views: { code: { code: { selected: counts, languages: [] } } },
  });
  const missing = summarize(null);
  assert.equal(missing.codeLines, null);
  assert.equal(summarize({ views: {} }).codeLines, null);
  const empty = summarize(
    withSelected({
      source_files: 0,
      analyzed_files: 0,
      missing_records: 0,
      code_lines: 0,
      comment_lines: 0,
      blank_lines: 0,
    }),
  );
  assert.equal(empty.codeLines, 0, "measured empty population is zero");
  const unsupported = summarize(
    withSelected({
      source_files: 1,
      analyzed_files: 0,
      missing_records: 1,
      code_lines: 0,
      comment_lines: 0,
      blank_lines: 0,
      coverage: { unsupported: 1 },
    }),
  );
  assert.equal(unsupported.codeLines, null, "unsupported-only population is unmeasured");

  const dir = (name, codeLines, children = []) => ({
    kind: "dir",
    name,
    path: name,
    metrics: { all: { code_lines: codeLines } },
    children,
  });
  const folderReport = clone(recording.report_exclude);
  folderReport.views.code.code.selected.code_lines = 100;
  folderReport.views.tree.tree = dir(".", 100, [
    dir("src", 40, [dir("src/nested", 40)]),
    dir("lib", 25),
    dir("empty", 0),
    { kind: "file", name: "main.py", path: "main.py", metrics: { all: { code_lines: 10 } } },
  ]);
  const folders = model.buildFolderRows(folderReport);
  assert.equal(folders.totalCodeLines, 100);
  assert.deepEqual(
    folders.rows.filter((row) => !row.isOther).map((row) => [row.path, row.codeLines]),
    [
      ["src", 40],
      ["lib", 25],
    ],
  );
  assert.equal(
    folders.rows.find((row) => row.isOther).codeLines,
    35,
    "direct files and omitted paths belong to the remainder once",
  );
  assert.equal(
    folders.rows.reduce((sum, row) => sum + row.codeLines, 0),
    100,
  );
  assert.equal(
    folders.rows.reduce((sum, row) => sum + row.share, 0),
    1,
  );
  folderReport.views.tree.tree.children = Array.from({ length: 7 }, (_, index) =>
    dir(`d${index}`, 10),
  );
  const bounded = model.buildFolderRows(folderReport);
  assert.equal(bounded.rows.filter((row) => !row.isOther).length, 5);
  assert.equal(bounded.rows.find((row) => row.isOther).codeLines, 50);
  assert.equal(
    bounded.rows.reduce((sum, row) => sum + row.codeLines, 0),
    100,
  );
  return {
    mixedReport: mixed,
    mixed: summary,
    unknown_code_lines: missing.codeLines,
    empty_code_lines: empty.codeLines,
    unsupported_code_lines: unsupported.codeLines,
    folder_remainder: folders.rows,
  };
}

async function main() {
  const model = await import(pathToFileURL(path.join(pluginDir, "code-analysis-model.js")).href);
  const view = await import(pathToFileURL(path.join(pluginDir, "code-analysis-view.js")).href);
  const { mixedReport, ...edgeCases } = exerciseModels(model);
  const partialHarness = makeHarness(view, () => mixedReport);
  await flush();
  const partial = snapshot(partialHarness.container);
  assert.ok(all(partialHarness.container, "ca-partial-note").length > 0);
  const unsupportedRow = partial.language_rows.find((row) => row.language === "css");
  assert.match(unsupportedRow.label, /Unmeasured/);
  assert.equal(unsupportedRow.cells[0], "—");
  assert.equal(partial.language_rows.find((row) => row.language === "shell").cells[0], "0");
  partialHarness.handle.dispose();
  const init = model.createInitialState();
  assert.equal(init.ignored, "exclude");
  assert.deepEqual(model.reportParams("/src/", init), {
    path: "src",
    ignored: "exclude",
    size: "apparent",
    time: "modified",
    include_files: "0",
  });
  const h = makeHarness(view, (params) => recording[`report_${params.ignored}`]);
  assertUnavailable(h.container);
  await flush();
  assert.equal(h.requests.length, 1);
  const excluded = snapshot(h.container);
  assert.match(excluded.summary, /134/);
  assert.equal([...walk(h.container)].filter((node) => node.localName === "table").length, 1);
  assert.equal(all(h.container, "ca-total-row").length, 0, "summary totals appear once");
  assert.equal(
    [...walk(h.container)].filter((node) => node.localName === "canvas" || node.dataset.chipKey)
      .length,
    0,
  );
  const ignored = h.ignored();
  assert.equal(ignored.checked, false);
  const diagnostics = one(one(h.container, "ca-diagnostics"), "section-disclosure-trigger");
  assert.equal(diagnostics.getAttribute("aria-expanded"), "false");
  assert.equal(one(h.container, "ca-diagnostics-body").hidden, true);
  dispatch(diagnostics, "click");
  assert.equal(diagnostics.getAttribute("aria-expanded"), "true");
  assert.equal(one(h.container, "ca-diagnostics-body").hidden, false);

  ignored.focus();
  toggle(ignored, true);
  assertUnavailable(h.container);
  assert.equal(h.ignored(), ignored, "scope control stays mounted while loading");
  await flush();
  const included = snapshot(h.container);
  assert.match(included.summary, /145/);
  assert.equal(globalThis.document.activeElement, ignored, "report redraw retains scope focus");

  const currentDiagnostics = () =>
    one(one(h.container, "ca-diagnostics"), "section-disclosure-trigger");
  currentDiagnostics().focus();
  h.handle.suspend();
  const beforeSuspend = h.requests.length;
  h.inventory();
  h.inventory();
  await flush();
  assert.equal(h.requests.length, beforeSuspend);
  h.handle.resume();
  await flush();
  assert.equal(h.requests.length, beforeSuspend + 1, "one deferred inventory refresh on resume");
  assert.equal(h.requests.at(-1).params.fresh, "1");
  assert.equal(h.ignored(), ignored);
  assert.equal(ignored.checked, true);
  assert.equal(
    globalThis.document.activeElement,
    currentDiagnostics(),
    "inventory refresh retains Diagnostics focus",
  );
  assert.equal(currentDiagnostics().getAttribute("aria-expanded"), "true");

  const fail = () => {
    const error = new Error("request failed");
    error.payload = { detail: "fdu report unavailable" };
    throw error;
  };
  h.status(() => ({
    ...recording.status,
    remedy: { text: "Install compatible fdu.", command: "brew install fdu" },
  }));
  h.respond(fail);
  toggle(ignored, false);
  assertUnavailable(h.container);
  await flush();
  assertUnavailable(h.container);
  const error = one(h.container, "ca-status-region").textContent;
  assert.match(error, /fdu report unavailable/);
  assert.match(one(h.container, "ca-remedy").textContent, /brew install fdu/);
  const retry = one(h.container, "ca-retry-btn");
  retry.focus();
  dispatch(retry, "click");
  await flush();
  assert.equal(
    globalThis.document.activeElement,
    one(h.container, "ca-retry-btn"),
    "failed retry retains focus",
  );
  h.respond((params) => recording[`report_${params.ignored}`]);
  dispatch(one(h.container, "ca-retry-btn"), "click");
  await flush();
  assert.equal(
    globalThis.document.activeElement,
    currentDiagnostics(),
    "Retry hands focus to Diagnostics",
  );
  assert.deepEqual(snapshot(h.container), excluded);
  assert.equal(h.requests.at(-1).params.fresh, "1");

  // An older status/remedy probe cannot change a newer successful population.
  const delayedStatus = Promise.withResolvers();
  h.status(() => delayedStatus.promise);
  h.respond(fail);
  toggle(ignored, true);
  await flush();
  assertUnavailable(h.container);
  h.respond(() => recording.report_exclude);
  toggle(ignored, false);
  await flush();
  delayedStatus.resolve({
    ...recording.status,
    remedy: { text: "stale remedy", command: "stale-command" },
  });
  await flush();
  assert.deepEqual(snapshot(h.container), excluded);
  assert.doesNotMatch(h.container.textContent, /stale remedy/);
  h.status(() => recording.status);

  const inProgress = Promise.withResolvers();
  h.respond(() => inProgress.promise);
  const reloading = h.handle.refresh({ path: "" });
  ignored.focus();
  inProgress.resolve(recording.report_exclude);
  await reloading;
  assert.equal(
    globalThis.document.activeElement,
    ignored,
    "a completed request cannot steal focus",
  );
  const delayed = Promise.withResolvers();
  h.respond(() => delayed.promise);
  toggle(ignored, true);
  await flush();
  const staleSignal = h.requests.at(-1).signal;
  assertUnavailable(h.container);
  h.respond(() => recording.report_exclude);
  toggle(ignored, false);
  await flush();
  assert.equal(staleSignal.aborted, true);
  delayed.resolve(recording.report_include);
  await flush();
  assert.deepEqual(
    snapshot(h.container),
    excluded,
    "late included report cannot replace excluded scope",
  );

  const delayedBeforeFailure = Promise.withResolvers();
  h.respond(() => delayedBeforeFailure.promise);
  toggle(ignored, true);
  await flush();
  h.respond(fail);
  toggle(ignored, false);
  await flush();
  delayedBeforeFailure.resolve(recording.report_include);
  await flush();
  assertUnavailable(h.container);
  assert.match(one(h.container, "ca-status-region").textContent, /fdu report unavailable/);
  h.respond(() => recording.report_exclude);
  dispatch(one(h.container, "ca-retry-btn"), "click");
  await flush();

  const pendingDispose = Promise.withResolvers();
  h.respond(() => pendingDispose.promise);
  const refresh = h.handle.refresh({ path: "src" });
  await flush();
  assert.equal(h.requests.at(-1).params.path, "src");
  assertUnavailable(h.container);
  h.handle.dispose();
  h.handle.dispose();
  assert.equal(h.subscribed(), false);
  assert.equal(h.requests.at(-1).signal.aborted, true);
  const disposedText = h.container.textContent;
  pendingDispose.resolve(recording.report_exclude);
  await refresh;
  await flush();
  assert.equal(
    h.container.textContent,
    disposedText,
    "disposed view cannot be repopulated by a late response",
  );
  const requestsAtDispose = h.requests.length;
  h.inventory();
  h.handle.resume();
  await h.handle.refresh({ path: "" });
  assert.equal(h.requests.length, requestsAtDispose);

  console.log(
    JSON.stringify(
      {
        default_ignored: init.ignored,
        excluded,
        included,
        partial,
        edge_cases: edgeCases,
        error,
        lifecycle: {
          report_only: true,
          clears_pending_and_failed_scope: true,
          retry_recovers: true,
          late_success_ignored: true,
          late_success_preserves_newer_error: true,
          late_status_ignored: true,
          control_focus_retained: true,
          suspended_refreshes_coalesced: true,
          disposed_reply_ignored: true,
        },
      },
      null,
      2,
    ),
  );
}
main().catch((error) => {
  console.error(error);
  process.exit(1);
});
