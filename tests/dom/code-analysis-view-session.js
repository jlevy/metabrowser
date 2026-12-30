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
 * Parse the HTML returned by production `mb.filterControls.groupHtml(...)` and
 * `checkHtml(...)` into FakeElement buttons and checkbox inputs so the browserless
 * session interacts with real `.chip` and `.filter-check` elements.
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
    const inputRe = /<input\b([^>]*)\/?>/g;
    for (const match of this._rawHtml.matchAll(inputRe)) {
      const input = new FakeElement("input");
      const attrRe = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
      for (const attr of match[1].matchAll(attrRe)) {
        input.setAttribute(attr[1], attr[2]);
      }
      input.checked = /\bchecked\b/.test(match[1]);
      this.append(input);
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

/** @param {any} input @param {boolean} checked */
function toggleCheckbox(input, checked) {
  input.checked = checked;
  for (let node = input; node; node = node.parentNode) {
    const fn = node.listeners?.get("change");
    if (typeof fn === "function") {
      fn({ target: input, currentTarget: node, preventDefault() {} });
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

  // 1. Default state invariant: ignored defaults strictly to "exclude", apparent bytes, modified time.
  const init = model.createInitialState();
  assert.equal(init.ignored, "exclude");
  assert.deepEqual(model.reportParams("", init), {
    path: "",
    ignored: "exclude",
    size: "apparent",
    time: "modified",
    include_files: "0",
  });
  assert.deepEqual(model.graphParams("", init), {
    path: "",
    ignored: "exclude",
  });

  // 2. Mount the production view against recorded answers.
  const requests = [];
  const opened = [];
  const tooltips = [];
  let inventoryListener = null;
  let forceReportError = false;

  const sdk = {
    createLoadingProgress,
    filterControls: {
      groupHtml: (spec) => realFilterControls.groupHtml(spec),
      checkHtml: (spec) => realFilterControls.checkHtml(spec),
      bind(rootEl, handlers) {
        const onClick = (event) => {
          const btn = event.target;
          if (btn?.dataset?.chipKey && btn?.dataset?.chipValue !== undefined) {
            handlers.onChange?.(btn.dataset.chipKey, btn.dataset.chipValue, "one");
          }
        };
        const onChange = (event) => {
          const input = event.target;
          if (input?.dataset?.chipCheck) {
            handlers.onToggle?.(input.dataset.chipCheck, Boolean(input.checked));
          }
        };
        rootEl.addEventListener("click", onClick);
        rootEl.addEventListener("change", onChange);
        return () => {
          if (rootEl.listeners.get("click") === onClick) {
            rootEl.listeners.delete("click");
          }
          if (rootEl.listeners.get("change") === onChange) {
            rootEl.listeners.delete("change");
          }
        };
      },
    },
    fileTypes: {
      families: [
        { id: "python", label: "Python" },
        { id: "javascript", label: "JavaScript" },
        { id: "markdown", label: "Markdown" },
        { id: "plain-text", label: "Plain text" },
      ],
      distributionKeyForExtension(ext) {
        const map = {
          ".py": "family:python",
          ".js": "family:javascript",
          ".md": "family:markdown",
        };
        return map[ext] ?? ext;
      },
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
    tooltip: {
      show(html, anchor) {
        tooltips.push({ html, anchor });
      },
      hide() {},
    },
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
        return recording[key];
      }
      if (route === "graph") {
        return recording.graph_exclude;
      }
      throw new Error(`unexpected route ${route}`);
    },
  };

  const container = new FakeElement("div");
  const handle = view.mountCodeAnalysisView(container, { path: "" }, sdk, {
    doc: globalThis.document,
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

  // Verify official family distribution key mapping (matches Overview file bars).
  assert.equal(model.resolveDistributionKey(sdk, "python"), "family:python");
  assert.equal(model.resolveDistributionKey(sdk, "text"), "family:plain-text");
  assert.equal(model.resolveDistributionKey(sdk, ".py"), "family:python");
  assert.equal(model.resolveDistributionKey(sdk, "unknown"), "");

  // Verify interactive vs static row hover opt-in (`Hover Answers Only an Action`).
  const codeSectionEl = findAll(container, (n) => n.dataset.section === "code")[0];
  const codeTrs = findAll(codeSectionEl, (n) => n.localName === "tr").slice(1);
  assert.ok(codeTrs[0].classes.has("data-grid-row-interactive"), "python row is interactive");
  assert.ok(
    !codeTrs[codeTrs.length - 1].classes.has("data-grid-row-interactive"),
    "Total row must stay static (no hover highlight)",
  );
  // Hovering the Python language row emits its rich analytics popover via mb.tooltip.show.
  codeTrs[0].listeners.get("mouseover")?.({ target: codeTrs[0] });
  assert.ok(
    tooltips.length >= 1 &&
      tooltips[0].html.includes("python") &&
      tooltips[0].html.includes("Graph:"),
    "Python row hover popover includes line + graph analytics",
  );
  // Age Distribution rows are purely static (no hover opt-in).
  const agesSectionEl = findAll(container, (n) => n.dataset.section === "ages")[0];
  const ageTrs = findAll(agesSectionEl, (n) => n.localName === "tr").slice(1);
  assert.ok(
    ageTrs.every((tr) => !tr.classes.has("data-grid-row-interactive")),
    "Age Distribution rows must stay static",
  );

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
  const extTrs = findAll(extRows, (n) => n.localName === "tr");
  assert.ok(
    extTrs.every((tr) => !tr.classes.has("data-grid-row-interactive")),
    "Classification > Extensions rows must stay static",
  );
  const extensionLabels = extTrs.map((tr) => tr.childNodes[0].textContent);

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

  // 5. Click-to-open navigates to the selected file path via real <a class="ca-path-link">.
  const firstFileLink = findAll(
    findAll(container, (n) => n.dataset.section === "files")[0],
    (n) => n.localName === "a" && n.classes.has("ca-path-link"),
  )[0];
  assert.ok(firstFileLink, "file open link present");
  click(firstFileLink);
  assert.equal(opened.length, 1);

  // 6. Toggle Show ignored checkbox -> re-fetches with ignored=include and updates KPIs.
  const showIgnoredInput = findAll(
    container,
    (n) => n.localName === "input" && n.dataset.chipCheck === "ca-include-ignored",
  )[0];
  assert.ok(showIgnoredInput, "Show ignored checkbox present");
  assert.equal(showIgnoredInput.checked, false, "Show ignored unchecked by default");
  toggleCheckbox(showIgnoredInput, true);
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

  // 8. Error + remedy fallback via /status when /report fails (with Retry .btn).
  forceReportError = true;
  await handle.refresh({ path: "" });
  await flushMicrotasks();
  const noticeNodes = findAll(container, (n) => n.classes.has("notice"));
  assert.ok(
    findAll(noticeNodes[0], (n) => n.localName === "button" && n.textContent === "Retry").length ===
      1,
    "error notice includes Retry button",
  );
  const notices = noticeNodes.map((n) =>
    findAll(n, (p) => p.localName === "p")
      .map((p) => p.textContent)
      .join(" "),
  );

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
