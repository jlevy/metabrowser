// Browserless session: Code Analysis folder tab controls, KPIs, 11 FDU breakdown
// tables, cross-filtering, click-to-open navigation, surface retention (suspend/resume/
// dispose), and error + remedy handling.
//
// Loads production `code-analysis-model.js` and `code-analysis-view.js` whole against
// route answers recorded in `tests/fixtures/code-analysis-responses.json` by
// `tests/test_code_analysis_view_session.py`. Exits 1 on any failed invariant.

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

globalThis.document = {
  head: new FakeElement("head"),
  createElement: (tag) => new FakeElement(tag),
};
const sandbox = createSdkSandbox();
sandbox.document = globalThis.document;
const { createLoadingProgress, filterControls: realFilterControls } = sandbox.metabrowser;

/**
 * Parse the HTML returned by production `mb.filterControls.groupHtml(...)` into
 * FakeElement chip buttons so the browserless session clicks real `.chip` elements.
 */
Object.defineProperty(FakeElement.prototype, "innerHTML", {
  get() {
    return this._rawHtml ?? "";
  },
  set(html) {
    this._rawHtml = String(html);
    this.replaceChildren();
    const buttonRe = /<button\b([^>]*)>([^<]*)<\/button>/g;
    for (const match of this._rawHtml.matchAll(buttonRe)) {
      const btn = new FakeElement("button");
      const attrRe = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
      for (const attr of match[1].matchAll(attrRe)) {
        btn.setAttribute(attr[1], attr[2]);
      }
      btn.textContent = match[2];
      this.append(btn);
    }
  },
});

/** @param {any} node */
function* walk(node) {
  for (const child of node.childNodes ?? []) {
    if (child instanceof FakeElement) {
      yield child;
      yield* walk(child);
    }
  }
}

/** @param {any} root @param {(el: any) => boolean} pred */
function findAll(root, pred) {
  return [...walk(root)].filter(pred);
}

/** @param {any} btn */
function click(btn) {
  for (let node = btn; node; node = node.parentNode) {
    const fn = node.listeners?.get("click");
    if (typeof fn === "function") {
      fn({ target: btn, currentTarget: node, preventDefault() {} });
    }
  }
}

async function flushMicrotasks(turns = 6) {
  for (let i = 0; i < turns; i += 1) {
    await Promise.resolve();
  }
}

async function main() {
  const model = await import(pathToFileURL(path.join(pluginDir, "code-analysis-model.js")).href);
  const view = await import(pathToFileURL(path.join(pluginDir, "code-analysis-view.js")).href);

  // 1. Default state invariant: ignored defaults strictly to "exclude".
  const init = model.createInitialState();
  assert.equal(init.ignored, "exclude");
  assert.deepEqual(model.reportParams("", init), {
    path: "",
    ignored: "exclude",
    size: "allocated",
    time: "changed",
    include_files: "0",
  });
  assert.deepEqual(model.graphParams("", init), {
    path: "",
    ignored: "exclude",
  });

  // 2. Mount the production view against recorded answers.
  const requests = [];
  const opened = [];
  let inventoryListener = null;
  let forceReportError = false;
  let forceGraphError = false;
  let pendingReport = null;

  const sdk = {
    createLoadingProgress,
    filterControls: {
      groupHtml: (spec) => realFilterControls.groupHtml(spec),
      bind(rootEl, handlers) {
        const listener = (event) => {
          const btn = event.target;
          if (btn?.dataset?.chipKey && btn?.dataset?.chipValue !== undefined) {
            handlers.onChange?.(btn.dataset.chipKey, btn.dataset.chipValue, "one");
          }
        };
        rootEl.addEventListener("click", listener);
        return () => {
          if (rootEl.listeners.get("click") === listener) {
            rootEl.listeners.delete("click");
          }
        };
      },
    },
    fileTypes: {
      distributionColor: (key) => ({
        key,
        light: `oklch(55% 0.14 ${(key.length * 37) % 360})`,
        dark: `oklch(72% 0.14 ${(key.length * 37) % 360})`,
      }),
    },
    navigation: {
      open(target) {
        opened.push(target);
        return Promise.resolve();
      },
    },
    tooltip: { hide() {} },
    onInventoryChange(cb) {
      inventoryListener = cb;
      return () => {
        inventoryListener = null;
      };
    },
    async fetchPluginData(pluginName, route, params) {
      assert.equal(pluginName, "code-analysis");
      requests.push({ route, params });
      if (forceReportError && route === "report") {
        const err = new Error("fdu unavailable");
        err.status = 503;
        err.payload = {
          type: "plugin_error",
          detail: "fdu is not on PATH; the Code Analysis tab is disabled.",
        };
        throw err;
      }
      if (route === "status") {
        return recording.status;
      }
      if (route === "report") {
        const key = params.ignored === "include" ? "report_include" : "report_exclude";
        // Resolve even when aborted to exercise the view's own ordering guarantee.
        if (pendingReport) {
          await pendingReport.promise;
        }
        return recording[key];
      }
      if (route === "graph") {
        if (forceGraphError) {
          throw new Error("graph unavailable");
        }
        return recording.graph_exclude;
      }
      throw new Error(`unexpected route ${route}`);
    },
  };

  const container = new FakeElement("div");
  let plateData = null;
  let plateActions;
  const handle = view.mountCodeAnalysisView(container, { path: "" }, sdk, {
    doc: globalThis.document,
    vizBridge: {
      mount: (_host, hooks) => {
        plateActions = hooks;
        return {
          update(data) {
            plateData = data;
          },
          dispose() {},
        };
      },
    },
  });
  await flushMicrotasks();

  // Initial mount must request report (ignored=exclude) and graph (ignored=exclude).
  assert.equal(requests[0].route, "report");
  assert.equal(requests[0].params.ignored, "exclude");
  assert.equal(requests[1].route, "graph");
  assert.equal(requests[1].params.ignored, "exclude");

  const kpisExclude = findAll(container, (n) => n.classes.has("ca-kpi-card")).map((card) => ({
    id: card.dataset.kpi,
    value: findAll(card, (n) => n.classes.has("ca-kpi-value"))[0]?.textContent,
    detail: findAll(card, (n) => n.classes.has("ca-kpi-detail"))[0]?.textContent,
  }));

  // Verify all 6 breakdown sections + diagnostics disclosure mounted.
  const sectionIds = findAll(container, (n) => n.localName === "section" && n.dataset.section).map(
    (s) => s.dataset.section,
  );
  assert.deepEqual(sectionIds, ["code", "documents", "tree", "classification", "files", "ages"]);

  // 3. Switch classification tab to "extensions".
  const extBtn = findAll(
    container,
    (n) =>
      n.localName === "button" &&
      n.dataset.chipKey === "ca-classification" &&
      n.dataset.chipValue === "extensions",
  )[0];
  assert.ok(extBtn, "extensions tab button present");
  click(extBtn);
  const extRows = findAll(
    findAll(container, (n) => n.dataset.section === "classification")[0],
    (n) => n.localName === "tbody",
  )[0];
  const extensionLabels = findAll(extRows, (n) => n.localName === "tr").map(
    (tr) => tr.childNodes[0].textContent,
  );

  // 4. Language cross-filter narrows Largest & Recent Files and shows filter chip.
  const jsLangBtn = findAll(
    findAll(container, (n) => n.dataset.section === "code")[0],
    (n) => n.localName === "button" && n.textContent.includes("javascript"),
  )[0];
  assert.ok(jsLangBtn, "javascript language filter button present");
  click(jsLangBtn);
  const filterChipText = findAll(container, (n) => n.classes.has("ca-filter-chip")).map(
    (c) => c.textContent,
  );
  const filesTbody = findAll(
    findAll(container, (n) => n.dataset.section === "files")[0],
    (n) => n.localName === "tbody",
  )[0];
  const filteredFileCount = filesTbody
    ? filesTbody.childNodes.filter((n) => n instanceof FakeElement).length
    : 0;
  // Clear filter again.
  click(findAll(container, (n) => n.classes.has("ca-filter-chip"))[0]);

  // 5. Click-to-open navigates to the selected file path.
  const firstFileBtn = findAll(findAll(container, (n) => n.dataset.section === "files")[0], (n) =>
    n.classes.has("ca-link-btn"),
  )[0];
  assert.ok(firstFileBtn, "file open button present");
  click(firstFileBtn);
  assert.equal(opened.length, 1);

  // 6. Toggle Ignored mode to "include" -> re-fetches with ignored=include and updates KPIs.
  const includeBtn = findAll(
    container,
    (n) =>
      n.localName === "button" &&
      n.dataset.chipKey === "ca-ignored" &&
      n.dataset.chipValue === "include",
  )[0];
  click(includeBtn);
  await flushMicrotasks();
  const kpisInclude = findAll(container, (n) => n.classes.has("ca-kpi-card")).map((card) => ({
    id: card.dataset.kpi,
    value: findAll(card, (n) => n.classes.has("ca-kpi-value"))[0]?.textContent,
  }));

  // 7. Surface retention lifecycle: inventory change while suspended defers refresh until resume.
  const countBeforeSuspend = requests.length;
  handle.suspend();
  inventoryListener?.();
  await flushMicrotasks();
  assert.equal(requests.length, countBeforeSuspend, "must not fetch while suspended");
  handle.resume();
  await flushMicrotasks();
  assert.ok(requests.length > countBeforeSuspend, "must fetch deferred refresh on resume");

  // 8. A failed change must not relabel the included population as excluded.
  const chooseIgnored = (value) =>
    click(
      findAll(
        container,
        (n) => n.dataset.chipKey === "ca-ignored" && n.dataset.chipValue === value,
      )[0],
    );
  const filesKpi = () => {
    const card = findAll(container, (n) => n.dataset.kpi === "files")[0];
    if (!card) {
      return null;
    }
    return findAll(card, (n) => n.classes.has("ca-kpi-value") || n.classes.has("ca-kpi-detail"))
      .map((n) => n.textContent)
      .join(" · ");
  };
  const refresh = () => findAll(container, (n) => n.classes.has("ca-refresh-btn"))[0];
  const assertUnavailable = () => {
    assert.equal(filesKpi(), null);
    assert.equal(findAll(container, (n) => n.dataset.section).length, 0);
    assert.equal(plateData.report, null);
    assert.equal(plateData.graph, null);
  };
  assert.match(filesKpi(), /8 files/);
  forceReportError = true;
  chooseIgnored("exclude");
  assertUnavailable();
  await flushMicrotasks();
  assertUnavailable();
  const notices = findAll(container, (n) => n.classes.has("notice")).map((n) => n.textContent);
  forceReportError = false;
  refresh().focus();
  click(refresh());
  await flushMicrotasks();
  assert.equal(globalThis.document.activeElement, refresh());
  const retry = filesKpi();
  assert.match(retry, /7 files.*gitignored excluded/);
  assert.equal(plateData.report.request.ignored, "exclude");

  // A superseded response must not overwrite a later result or its partial failure.
  const delayed = Promise.withResolvers();
  pendingReport = delayed;
  chooseIgnored("include");
  assertUnavailable();
  pendingReport = null;
  forceGraphError = true;
  chooseIgnored("exclude");
  await flushMicrotasks();
  delayed.resolve();
  await flushMicrotasks();
  const graphWarning = findAll(container, (n) => n.classes.has("notice"))[0]?.textContent;
  assert.match(graphWarning, /graph/i);
  assert.equal(filesKpi(), retry);
  assert.equal(plateData.graph, null);
  forceGraphError = false;
  click(refresh());
  await flushMicrotasks();
  assert.equal(plateData.graph.totals.cycles, 1);
  assert.equal(findAll(container, (n) => n.classes.has("notice")).length, 0);

  // A graph failure still leaves the report's files in the focused source list.
  const sourceList = new FakeElement("select");
  sourceList.className = "ca-source-browser";
  findAll(container, (n) => n.classes.has("ca-viz-slot"))[0].append(sourceList);
  sourceList.focus();
  forceGraphError = true;
  await handle.refresh({ path: "" });
  assert.equal(globalThis.document.activeElement, sourceList);
  plateActions.onOpenPath("guide.md", { source: true });
  assert.deepEqual(opened.at(-1), { path: "guide.md", query: "plain=1" });
  plateActions.onOpenPath("guide.md", { line: 4, endLine: 9 });
  assert.deepEqual(opened.at(-1), { path: "guide.md", fragment: "L4-L9" });

  // Losing the whole report moves focus to a reachable retry.
  forceReportError = true;
  await handle.refresh({ path: "" });
  assert.equal(globalThis.document.activeElement, refresh());

  refresh().focus();
  click(refresh());
  await flushMicrotasks();
  assertUnavailable();
  assert.equal(globalThis.document.activeElement, refresh());

  // 9. Dispose tears down inventory subscription cleanly.
  handle.dispose();
  assert.equal(inventoryListener, null, "dispose must unsubscribe onInventoryChange");

  console.log(
    JSON.stringify(
      {
        default_ignored: init.ignored,
        sections: sectionIds,
        kpis_exclude: kpisExclude,
        kpis_include: kpisInclude,
        extensions: extensionLabels,
        filter_chip: filterChipText,
        filtered_files_count: filteredFileCount,
        opened_targets: opened,
        error_notices: notices,
        retry_files: retry,
        graph_warning: graphWarning,
      },
      null,
      2,
    ),
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
