// Run the production Code tab model, view, shared Canvas2D runtime, and Cycle Inspector
// against recorded route responses. Synthetic cases protect measured-zero semantics,
// aggregate conservation, TSX/JSX family merging, and lifecycle races.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");
const pluginDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/code_analysis");
const recording = {
  ...JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/code-analysis-responses.json"), "utf8"),
  ),
  ...JSON.parse(
    fs.readFileSync(
      path.join(repoRoot, "tests/fixtures/code-analysis-graph-responses.json"),
      "utf8",
    ),
  ),
};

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
  constructor(tag) {
    super(tag);
    this.width = 0;
    this.height = 0;
    this.clientWidth = 720;
    this.clientHeight = 480;
    this.value = "100";
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: this.clientWidth, height: this.clientHeight };
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector) {
    const out = [];
    const cls = selector.startsWith(".") ? selector.slice(1) : null;
    const visit = (node) => {
      for (const child of node.childNodes ?? []) {
        if (child instanceof FakeElement) {
          if (cls && child.classes.has(cls)) {
            out.push(child);
          }
          visit(child);
        }
      }
    };
    visit(this);
    return out;
  }
  removeEventListener(type, listener) {
    if (this.listeners.get(type) === listener) {
      this.listeners.delete(type);
    }
  }
  set innerHTML(html) {
    this.replaceChildren();
    for (const match of String(html).matchAll(/<input\b([^>]*)\/?\s*>/g)) {
      const node = new Element("input");
      for (const attr of match[1].matchAll(/([\w-]+)="([^"]*)"/g)) {
        node.setAttribute(attr[1], attr[2]);
      }
      node.checked = /\bchecked\b/.test(match[1]);
      this.append(node);
    }
    for (const match of String(html).matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)) {
      const node = new Element("button");
      for (const attr of match[1].matchAll(/([\w-]+)="([^"]*)"/g)) {
        node.setAttribute(attr[1], attr[2]);
      }
      node.textContent = match[2].replace(/<[^>]+>/g, "").trim();
      this.append(node);
    }
  }
}

globalThis.document = {
  documentElement: new Element("html"),
  head: new Element("head"),
  body: new Element("body"),
  createElement: (tag) => new Element(tag),
};
const { metabrowser } = createSdkSandbox({ document: globalThis.document });

function dispatch(target, type) {
  assert.ok(target, `target for ${type}`);
  let stopped = false;
  for (let node = target; node && !stopped; node = node.parentNode) {
    node.listeners?.get(type)?.({
      target,
      currentTarget: node,
      preventDefault() {},
      stopPropagation() {
        stopped = true;
      },
    });
  }
}
function toggle(input, checked) {
  input.checked = checked;
  dispatch(input, "change");
}
async function flush() {
  for (let i = 0; i < 4; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}
const clone = (value) => structuredClone(value);

function makeHarness(
  view,
  {
    reportReply = (params) => recording[`report_${params.ignored}`],
    graphReply = (params) => recording[`graph_${params.ignored ?? "exclude"}`],
    historyReply = () => recording.history,
    useStream = false,
    useTally = false,
    mountRiverPanel,
    mountContoursPanel,
  } = {},
) {
  const requests = [];
  const openedPaths = [];
  const openedTargets = [];
  const tooltipEvents = [];
  let inFlight = 0;
  let maxConcurrent = 0;
  let listener = null;
  let respondReport = reportReply;
  let respondGraph = graphReply;
  let respondHistory = historyReply;
  let statusReply = () => recording.status;
  const container = new Element("div");
  globalThis.document.body.append(container);

  function executeRoute(plugin, route, params, options) {
    assert.equal(plugin, "code-analysis");
    const entry = {
      route,
      params: { ...params },
      signal: options?.signal,
      onProgress: options?.onProgress ?? null,
    };
    requests.push(entry);
    inFlight += 1;
    if (inFlight > maxConcurrent) {
      maxConcurrent = inFlight;
    }
    let settled = false;
    const finish = () => {
      if (!settled) {
        settled = true;
        inFlight = Math.max(0, inFlight - 1);
      }
    };
    options?.signal?.addEventListener?.("abort", finish, { once: true });
    let pending;
    if (route === "status") {
      pending = Promise.resolve().then(statusReply);
    } else if (route === "graph") {
      pending = Promise.resolve().then(() => respondGraph(params, options));
    } else if (route === "history") {
      pending = Promise.resolve().then(() => respondHistory(params, options));
    } else {
      assert.equal(route, "report");
      assert.equal(params.include_files, "0", "report never requests a per-file slice");
      pending = Promise.resolve().then(() => respondReport(params, options));
    }
    return pending.finally(finish);
  }

  const sdk = {
    createLoadingProgress: metabrowser.createLoadingProgress,
    ...(useTally ? { createTallyProgress: metabrowser.createTallyProgress } : {}),
    formatInteger: metabrowser.formatInteger,
    shortCommit: metabrowser.shortCommit,
    filterControls: {
      ...metabrowser.filterControls,
      bind(root, handlers) {
        const onChange = ({ target }) => {
          if (target.dataset.chipCheck) {
            handlers.onToggle?.(target.dataset.chipCheck, target.checked);
          }
        };
        const onClick = ({ target }) => {
          for (let cur = target; cur; cur = cur.parentNode) {
            if (cur.dataset?.chipKey && cur.dataset?.chipValue !== undefined) {
              handlers.onChange?.(cur.dataset.chipKey, cur.dataset.chipValue, "one");
              return;
            }
          }
        };
        root.addEventListener("change", onChange);
        root.addEventListener("click", onClick);
        return () => {
          root.removeEventListener("change", onChange);
          root.removeEventListener("click", onClick);
        };
      },
    },
    fileTypes: metabrowser.fileTypes,
    navigation: {
      open(target, openOptions) {
        openedPaths.push(target.path);
        openedTargets.push({
          path: target.path,
          fragment: target.fragment ?? null,
          viewId: openOptions?.viewId ?? null,
        });
        return Promise.resolve();
      },
    },
    tooltip: {
      show(html, anchor) {
        tooltipEvents.push({ type: "show", html, anchor });
      },
      hide(within) {
        tooltipEvents.push({ type: "hide", within });
      },
    },
    sourceKind: () => "filesystem",
    onInventoryChange(callback) {
      listener = callback;
      return () => {
        listener = null;
      };
    },
    fetchPluginData(plugin, route, params, options) {
      return executeRoute(plugin, route, params, options);
    },
    ...(useStream
      ? {
          fetchPluginDataStream(plugin, route, params, options) {
            return executeRoute(plugin, route, params, options);
          },
        }
      : {}),
  };
  const mountOpts = { doc: globalThis.document };
  if (mountRiverPanel !== undefined) {
    mountOpts.mountRiverPanel = mountRiverPanel;
  }
  if (mountContoursPanel !== undefined) {
    mountOpts.mountContoursPanel = mountContoursPanel;
  }
  const handle = view.mountCodeAnalysisView(container, { path: "" }, sdk, mountOpts);
  return {
    container,
    handle,
    requests,
    openedPaths,
    openedTargets,
    tooltipEvents,
    maxConcurrent() {
      return maxConcurrent;
    },
    inFlight() {
      return inFlight;
    },
    respond(next) {
      respondReport = next;
    },
    respondGraph(next) {
      respondGraph = next;
    },
    respondHistory(next) {
      respondHistory = next;
    },
    status(next) {
      statusReply = next;
    },
    inventory(changedPaths) {
      listener?.(changedPaths);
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
  const totalRow = all(container, "ca-total-row")[0] ?? null;
  const totals = totalRow
    ? {
        label: totalRow.childNodes.find((cell) => cell.localName === "th")?.textContent ?? "",
        cells: totalRow.childNodes
          .filter((cell) => cell.localName === "td")
          .map((cell) => cell.textContent),
      }
    : null;
  return {
    totals,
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
  for (const className of ["ca-language-table", "ca-total-row", "ca-folder-list"]) {
    assert.equal(all(container, className).length, 0, `pending/error clears .${className}`);
  }
}

function exerciseCanvasRuntime(vizCanvas, canvasMotion) {
  const hex = vizCanvas.parseOklchCss("oklch(54.14% 0.1337 246.71)");
  assert.match(hex, /^#[0-9a-f]{6}$/);
  const baseLch = vizCanvas.srgbToOklch(
    Number.parseInt(hex.slice(1, 3), 16),
    Number.parseInt(hex.slice(3, 5), 16),
    Number.parseInt(hex.slice(5, 7), 16),
  );
  const hovLight = vizCanvas.hoverColor(hex, false);
  const hovDark = vizCanvas.hoverColor(hex, true);
  const hovLch = vizCanvas.srgbToOklch(
    Number.parseInt(hovLight.slice(1, 3), 16),
    Number.parseInt(hovLight.slice(3, 5), 16),
    Number.parseInt(hovLight.slice(5, 7), 16),
  );
  const hueDiff = Math.abs(baseLch.h - hovLch.h);
  const oklchHuePreserved = Math.min(hueDiff, 360 - hueDiff) < 3.0 && hovLight !== hovDark;
  assert.ok(oklchHuePreserved, "hoverColor keeps hue invariant");
  assert.equal(vizCanvas.safeCssColor("javascript:alert(1)", "#123456"), "#123456");
  assert.ok(vizCanvas.pickReadableInk("#000000") === "#ffffff");

  const themeSdk = {
    fileTypes: {
      families: [{ id: "python", label: "Python" }],
      distributionKeyForExtension: () => "",
      distributionColor: (k) =>
        k === "family:python"
          ? { key: k, light: "oklch(54.14% 0.1337 246.71)", dark: "oklch(75% 0.1241 246.71)" }
          : null,
    },
  };
  const theme = vizCanvas.readHostVizTheme(globalThis.document, themeSdk);
  const pyHex = theme.resolveFamilyHex("python", false);
  const pyDarkHex = theme.resolveFamilyHex("python", true);
  assert.match(pyHex, /^#[0-9a-f]{6}$/);
  assert.notEqual(pyHex, pyDarkHex, "light and dark family colors differ");

  const calls = [];
  const fakeCtx = {
    globalAlpha: 1,
    setTransform() {},
    clearRect() {},
    drawImage() {},
    save() {},
    restore() {},
    fillRect(...args) {
      calls.push(args);
    },
    strokeRect() {},
    beginPath() {},
    moveTo() {},
    quadraticCurveTo() {},
    lineTo() {},
    closePath() {},
    fill() {},
    stroke() {},
    setLineDash() {},
    measureText: (s) => ({ width: String(s).length * 6 }),
    fillText() {},
  };
  const fakeCanvas = {
    width: 100,
    height: 50,
    ownerDocument: {
      documentElement: globalThis.document.documentElement,
      createElement: () => ({ width: 0, height: 0, getContext: () => fakeCtx }),
    },
    getContext: () => fakeCtx,
  };
  const comp = canvasMotion.createStageCompositor(fakeCanvas, {
    reducedMotionFn: () => true,
  });
  comp.render({
    tw: 200,
    th: 100,
    transition: "layout",
    paint(ctx) {
      vizCanvas.drawCrispRect(ctx, 1, 1, 40, 20, { fillStyle: pyHex, strokeStyle: theme.border });
      vizCanvas.drawGracefulArc(ctx, 2, 2, 30, 15, { color: theme.accent, arrow: true });
      vizCanvas.drawPill(ctx, 5, 5, 48, 16, { label: "Python", fillStyle: theme.surface });
    },
  });
  assert.ok(calls.length > 0, "compositor painted frame");
  comp.suspend();
  const motionSuspendedZero = fakeCanvas.width === 0 && fakeCanvas.height === 0;
  assert.ok(motionSuspendedZero, "suspend releases canvas backing store");
  comp.destroy();

  return {
    oklch_hue_preserved: oklchHuePreserved,
    python_hex: pyHex,
    motion_suspended_zero: motionSuspendedZero,
  };
}

function exerciseModels(model, cycleMod) {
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

  // TSX belongs to TypeScript family, JSX belongs to JavaScript family, C/C++ to c-cpp.
  assert.equal(model.canonicalLanguageFamily(metabrowser, "tsx"), "typescript");
  assert.equal(model.canonicalLanguageFamily(metabrowser, "jsx"), "javascript");
  assert.equal(model.canonicalLanguageFamily(metabrowser, "c"), "c-cpp");
  assert.equal(model.canonicalLanguageFamily(metabrowser, "cpp"), "c-cpp");
  assert.equal(model.graphDialectsForFamily("typescript"), "typescript,tsx");
  assert.equal(model.graphDialectsForFamily("javascript"), "javascript,jsx");
  assert.equal(model.graphDialectsForFamily("c-cpp"), "c,cpp");
  const fdu081Langs = ["python", "javascript", "jsx", "typescript", "tsx", "rust", "lean"];
  const fduV2Langs = [...fdu081Langs, "c", "cpp"];
  assert.equal(model.graphDialectsForFamily("c-cpp", fdu081Langs), null);
  assert.equal(model.graphDialectsForFamily("c-cpp", fduV2Langs), "c,cpp");
  assert.equal(model.graphDialectsForFamily("c-cpp", ["python", "c"]), "c");
  assert.deepEqual(
    model.supportedGraphLanguages({ fdu: { capabilities: { graph_languages: fduV2Langs } } }, null),
    fduV2Langs,
  );
  assert.deepEqual(
    model.supportedGraphLanguages(
      { fdu: { capabilities: { graph_languages: fdu081Langs } } },
      { supported_languages: fduV2Langs },
    ),
    fduV2Langs,
  );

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
  assert.equal(folders.rows.find((row) => row.isOther).codeLines, 35);
  assert.equal(
    folders.rows.reduce((sum, row) => sum + row.share, 0),
    1,
  );

  // Hotspots honest subset disclosure + cycle extraction.
  const hotspots = model.buildHotspotsModel(
    recording.graph_exclude,
    null,
    metabrowser.formatInteger,
  );
  assert.equal(hotspots.cycleCount, 1);
  assert.ok(hotspots.tangleRows.length > 0);
  assert.ok(hotspots.largestRows.length > 0);
  assert.ok(hotspots.blastRows.length > 0);
  assert.ok(hotspots.depRows.length > 0);

  const sccs = cycleMod.extractCodeCycleSccs(
    recording.graph_exclude.files,
    recording.graph_exclude.edges,
  );
  const cycleModel = cycleMod.buildCycleInspectorModel(sccs, { focusPath: "src/a.py" });
  assert.equal(sccs.length, 1);
  assert.deepEqual(cycleModel.loop, ["src/a.py", "src/b.py", "src/a.py"]);

  return {
    mixedReport: mixed,
    mixed: summary,
    unknown_code_lines: missing.codeLines,
    empty_code_lines: empty.codeLines,
    unsupported_code_lines: unsupported.codeLines,
    folder_remainder: folders.rows,
    cycle_inspector: {
      scc_count: sccs.length,
      loop: cycleModel.loop,
      edge_count: cycleModel.visibleEdges.length,
    },
  };
}

async function exerciseNavigationAndTallies(view, riverMod, contoursMod) {
  // 1. Concurrency budget (<= 2 open streams before /report settles) + live Tier 1 -> Tier 2 tallies.
  const pendingReport = Promise.withResolvers();
  const pendingGraph = Promise.withResolvers();
  const pendingHistory = Promise.withResolvers();
  const h = makeHarness(view, {
    reportReply: () => pendingReport.promise,
    graphReply: () => pendingGraph.promise,
    historyReply: () => pendingHistory.promise,
    useStream: true,
    useTally: true,
    mountRiverPanel: riverMod.mountCodeRiverPanel,
    mountContoursPanel: contoursMod.mountComplexityContoursPanel,
  });

  // Only /report and /graph launch on tick 0; /history waits until /report settles.
  assert.deepEqual(
    h.requests.map((r) => r.route).sort(),
    ["graph", "report"],
    "only /report and /graph start before /report settles",
  );
  assert.ok(h.maxConcurrent() <= 2, "at most 2 concurrent requests open before /report settles");

  // Top status slot mounts Tier 1 wrapper and upgrades in place on /report progress.
  const statusRegion = one(h.container, "ca-status-region");
  const reportWrapper = one(statusRegion, "mb-delayed-loading");
  assert.equal(reportWrapper.getAttribute("aria-label"), "Analyzing code metrics");
  assert.equal(reportWrapper.textContent, "");
  const reportReq = h.requests.find((r) => r.route === "report");
  assert.ok(typeof reportReq?.onProgress === "function", "report uses streaming onProgress");
  reportReq.onProgress({
    count: 40,
    total: 100,
    unit: "file",
    verb: "analyzed",
    showUnit: true,
  });
  assert.equal(
    one(statusRegion, "mb-delayed-loading"),
    reportWrapper,
    "report Tier 1 -> Tier 2 upgrade keeps the same delayed wrapper",
  );
  const reportTallyText = reportWrapper.textContent;
  assert.equal(reportTallyText, "40 of 100 files analyzed");

  // Resolve /report -> clears top tally, paints summary, and launches /history while staying <= 2 concurrent.
  pendingReport.resolve(recording.report_exclude);
  await h.handle.ready;
  await flush();
  assert.equal(reportWrapper.parentNode, null, "report tally cleared on completion");
  const historyReq = h.requests.find((r) => r.route === "history");
  assert.ok(historyReq, "/history launches immediately after /report settles");
  assert.equal(
    h.maxConcurrent(),
    2,
    "never exceeds 2 concurrent streams across /report -> /history",
  );

  // Complexity Contours, Hotspots, and Code River each start at Tier 1 on their own persistent wrapper
  // with breathing boxes (hiding empty frames/canvases until data arrives).
  const contoursSlot = one(h.container, "ca-contours-slot");
  const contoursNote = one(contoursSlot, "ca-contours-note");
  const contoursSplit = one(contoursSlot, "ca-contours-split");
  assert.equal(contoursSplit.hidden, true, "contours split hidden while /graph is pending");
  const contoursWrapper = one(contoursNote, "mb-delayed-loading");
  assert.equal(contoursWrapper.getAttribute("aria-label"), "Graphing code structure");
  assert.equal(contoursWrapper.textContent, "");
  assert.equal(
    contoursWrapper.classes.has("mb-loading-block"),
    true,
    "contours starts as a breathing box",
  );

  const hotspotsHost = one(h.container, "ca-hotspots-host");
  const hotspotsWrapper = one(hotspotsHost, "mb-delayed-loading");
  assert.equal(hotspotsWrapper.getAttribute("aria-label"), "Graphing code structure");
  assert.equal(hotspotsWrapper.textContent, "");
  assert.equal(
    hotspotsWrapper.classes.has("mb-loading-block"),
    true,
    "hotspots starts as a breathing box",
  );

  const riverSlot = one(h.container, "ca-river-slot");
  const riverNote = one(riverSlot, "ca-river-note");
  const riverFrame = one(riverSlot, "ca-river-frame");
  assert.equal(riverFrame.hidden, true, "river frame hidden while /history is pending");
  const riverWrapper = one(riverNote, "mb-delayed-loading");
  assert.equal(riverWrapper.getAttribute("aria-label"), "Scanning Git commit history");
  assert.equal(riverWrapper.textContent, "");
  assert.equal(
    riverWrapper.classes.has("mb-loading-block"),
    true,
    "river starts as a breathing box",
  );

  // Stream /graph progress -> upgrades Contours & Hotspots wrappers in place without remounting.
  const graphReq = h.requests.find((r) => r.route === "graph");
  graphReq.onProgress({
    count: 120,
    total: 200,
    unit: "file",
    verb: "graphed",
    showUnit: true,
  });
  assert.equal(one(contoursNote, "mb-delayed-loading"), contoursWrapper);
  assert.equal(one(hotspotsHost, "mb-delayed-loading"), hotspotsWrapper);
  const contoursTallyText = contoursWrapper.textContent;
  const hotspotsTallyText = hotspotsWrapper.textContent;
  assert.equal(contoursTallyText, "120 of 200 files graphed");
  assert.equal(hotspotsTallyText, "120 of 200 files graphed");

  // Stream /history progress -> upgrades Code River wrapper in place without remounting.
  historyReq.onProgress({
    count: 420,
    total: 861,
    unit: "commit",
    verb: "scanned",
    showUnit: true,
  });
  assert.equal(one(riverNote, "mb-delayed-loading"), riverWrapper);
  const riverTallyText = riverWrapper.textContent;
  assert.equal(riverTallyText, "420 of 861 commits scanned");

  // Resolving /graph clears graph tallies while keeping Code River's active tally wrapper intact.
  pendingGraph.resolve(recording.graph_exclude);
  await flush();
  assert.equal(contoursWrapper.parentNode, null, "contours tally cleared on /graph completion");
  assert.equal(hotspotsWrapper.parentNode, null, "hotspots tally cleared on /graph completion");
  assert.equal(
    one(riverNote, "mb-delayed-loading"),
    riverWrapper,
    "Code River tally wrapper survives /graph settlement without remount",
  );
  assert.equal(riverWrapper.textContent, "420 of 861 commits scanned");

  // Resolving /history clears Code River's tally cleanly.
  pendingHistory.resolve(recording.history);
  await flush();
  assert.equal(riverWrapper.parentNode, null, "river tally cleared on /history completion");
  assert.equal(all(h.container, "mb-delayed-loading").length, 0);

  // Clicking a subfolder in "Where the Code Lives" preserves the #code view target.
  const folderBtn = one(h.container, "ca-folder-link");
  dispatch(folderBtn, "click");
  const subfolderTarget = h.openedTargets.at(-1);
  assert.deepEqual(subfolderTarget, { path: "src", fragment: "code", viewId: "code" });

  // Settled suspend() -> resume() with no mutations issues zero extra requests.
  const beforeSettledSuspend = h.requests.length;
  h.handle.suspend();
  h.handle.resume();
  await flush();
  assert.equal(
    h.requests.length,
    beforeSettledSuspend,
    "settled suspend/resume issues zero extra requests",
  );

  // Working-tree onInventoryChange refreshes /report + /graph (fresh=1) WITHOUT re-fetching /history.
  h.respond((params) => recording[`report_${params.ignored}`]);
  h.respondGraph((params) => recording[`graph_${params.ignored ?? "exclude"}`]);
  h.respondHistory(() => recording.history);
  const beforeActiveInv = h.requests.length;
  const scheduled = [];
  const origSetTimeout = globalThis.setTimeout;
  const origClearTimeout = globalThis.clearTimeout;
  globalThis.setTimeout = (fn) => {
    scheduled.push(fn);
    return scheduled.length;
  };
  globalThis.clearTimeout = () => {};
  try {
    h.inventory(["src/app.py"]);
    assert.equal(scheduled.length, 1, "active working-tree change schedules debounced refresh");
    scheduled[0]();
  } finally {
    globalThis.setTimeout = origSetTimeout;
    globalThis.clearTimeout = origClearTimeout;
  }
  await flush();
  const activeInvReqs = h.requests.slice(beforeActiveInv);
  assert.deepEqual(
    activeInvReqs.map((r) => r.route).sort(),
    ["graph", "report"],
    "active working-tree edit skips /history",
  );
  assert.ok(
    activeInvReqs.every((r) => r.params.fresh === "1"),
    "active working-tree edit passes fresh=1 to /report and /graph",
  );

  // Suspended working-tree edit -> resume refreshes /report + /graph (fresh=1) WITHOUT /history.
  const beforeDirtyResume = h.requests.length;
  h.handle.suspend();
  h.inventory(["src/app.py"]);
  h.handle.resume();
  await flush();
  const dirtyResumeReqs = h.requests.slice(beforeDirtyResume);
  assert.deepEqual(
    dirtyResumeReqs.map((r) => r.route).sort(),
    ["graph", "report"],
    "dirty resume skips /history when already hydrated",
  );
  assert.ok(dirtyResumeReqs.every((r) => r.params.fresh === "1"));

  // Folder switch via refresh({ path: "src" }) uses cache first (no fresh=1); same-folder refresh busts cache.
  const beforeFolderSwitch = h.requests.length;
  await h.handle.refresh({ path: "src" });
  await flush();
  const folderSwitchReqs = h.requests.slice(beforeFolderSwitch);
  assert.deepEqual(folderSwitchReqs.map((r) => r.route).sort(), ["graph", "history", "report"]);
  assert.ok(
    folderSwitchReqs.every((r) => r.params.fresh === undefined),
    "folder switch never cache-busts /report, /graph, or /history",
  );

  const beforeSameRefresh = h.requests.length;
  await h.handle.refresh({ path: "src" });
  await flush();
  const sameRefreshReqs = h.requests.slice(beforeSameRefresh);
  assert.deepEqual(sameRefreshReqs.map((r) => r.route).sort(), ["graph", "history", "report"]);
  assert.ok(
    sameRefreshReqs.every((r) => r.params.fresh === "1"),
    "explicit same-folder refresh passes fresh=1 to /report, /graph, and /history",
  );
  h.handle.dispose();

  // 2. Mid-load suspend() aborts /report, /graph, and /history signals immediately; resume() reattaches non-fresh.
  const midReport = Promise.withResolvers();
  const midGraph = Promise.withResolvers();
  const hMidInitial = makeHarness(view, {
    reportReply: () => midReport.promise,
    graphReply: () => midGraph.promise,
    useStream: true,
    useTally: true,
    mountRiverPanel: riverMod.mountCodeRiverPanel,
    mountContoursPanel: contoursMod.mountComplexityContoursPanel,
  });
  const initReportSig = hMidInitial.requests.find((r) => r.route === "report").signal;
  const initGraphSig = hMidInitial.requests.find((r) => r.route === "graph").signal;
  assert.equal(initReportSig.aborted, false);
  assert.equal(initGraphSig.aborted, false);
  hMidInitial.handle.suspend();
  assert.equal(initReportSig.aborted, true, "suspend aborts in-flight /report immediately");
  assert.equal(initGraphSig.aborted, true, "suspend aborts in-flight /graph immediately");
  hMidInitial.respond((params) => recording[`report_${params.ignored}`]);
  hMidInitial.respondGraph((params) => recording[`graph_${params.ignored ?? "exclude"}`]);
  const beforeInitialResume = hMidInitial.requests.length;
  hMidInitial.handle.resume();
  await flush();
  const resumedInitReqs = hMidInitial.requests.slice(beforeInitialResume);
  assert.deepEqual(resumedInitReqs.map((r) => r.route).sort(), ["graph", "history", "report"]);
  assert.ok(
    resumedInitReqs.every((r) => r.params.fresh === undefined),
    "resume after mid-initial suspend reattaches without fresh=1",
  );
  hMidInitial.handle.dispose();

  // Mid-secondary suspend() aborts /graph and /history while keeping painted /report mounted.
  const midSecGraph = Promise.withResolvers();
  const midSecHistory = Promise.withResolvers();
  const hMidSec = makeHarness(view, {
    graphReply: () => midSecGraph.promise,
    historyReply: () => midSecHistory.promise,
    useStream: true,
    useTally: true,
    mountRiverPanel: riverMod.mountCodeRiverPanel,
    mountContoursPanel: contoursMod.mountComplexityContoursPanel,
  });
  await hMidSec.handle.ready;
  await flush();
  const secGraphSig = hMidSec.requests.find((r) => r.route === "graph").signal;
  const secHistorySig = hMidSec.requests.find((r) => r.route === "history").signal;
  assert.equal(secGraphSig.aborted, false);
  assert.equal(secHistorySig.aborted, false);
  hMidSec.handle.suspend();
  assert.equal(secGraphSig.aborted, true, "suspend aborts in-flight /graph");
  assert.equal(secHistorySig.aborted, true, "suspend aborts in-flight /history");
  assert.ok(
    one(hMidSec.container, "ca-total-row").textContent.includes("134"),
    "suspend keeps already-painted /report mounted",
  );
  hMidSec.respondGraph((params) => recording[`graph_${params.ignored ?? "exclude"}`]);
  hMidSec.respondHistory(() => recording.history);
  const beforeSecResume = hMidSec.requests.length;
  hMidSec.handle.resume();
  await flush();
  const resumedSecReqs = hMidSec.requests.slice(beforeSecResume);
  assert.deepEqual(resumedSecReqs.map((r) => r.route).sort(), ["graph", "history", "report"]);
  assert.ok(
    resumedSecReqs.every((r) => r.params.fresh === undefined),
    "resume after mid-secondary suspend reattaches without fresh=1",
  );
  hMidSec.handle.dispose();

  return {
    max_concurrent_streams: h.maxConcurrent(),
    history_waited_for_report: true,
    report_tally_upgraded_in_place: reportTallyText,
    contours_tally_upgraded_in_place: contoursTallyText,
    hotspots_tally_upgraded_in_place: hotspotsTallyText,
    river_tally_upgraded_in_place: riverTallyText,
    tallies_cleared_on_completion: true,
    suspend_aborts_in_flight: true,
    resume_reattaches_non_fresh: true,
    settled_resume_zero_requests: true,
    inventory_change_skips_history: true,
    folder_switch_non_fresh: true,
    same_folder_refresh_fresh: true,
    subfolder_preserves_code_fragment: subfolderTarget,
  };
}

async function exerciseCppCapabilityGating(view) {
  const fdu081Langs = ["python", "javascript", "jsx", "typescript", "tsx", "rust", "lean"];
  const fduV2Langs = [...fdu081Langs, "c", "cpp"];
  const makeCppReport = (supportedLangs) => {
    const rep = clone(recording.report_exclude);
    rep.fdu = {
      version: supportedLangs.includes("cpp") ? "0.10.0" : "0.8.1",
      capabilities_probed: supportedLangs.includes("cpp"),
      supported_graph_languages: supportedLangs,
      capabilities: {
        graph_supported: true,
        graph_ignored_flag_supported: supportedLangs.includes("cpp"),
        graph_languages: supportedLangs,
      },
    };
    rep.views.code.code.languages = [
      ...rep.views.code.code.languages,
      {
        language: "cpp",
        share: { numerator: 40, denominator: 174 },
        selected: {
          source_files: 2,
          analyzed_files: 2,
          code_lines: 40,
          comment_lines: 4,
          blank_lines: 5,
        },
      },
    ];
    return rep;
  };
  const makeTruncatedGraph = (supportedLangs) => {
    const g = clone(recording.graph_exclude);
    g.supported_languages = supportedLangs;
    g.totals.files_truncated = true;
    return g;
  };

  // 1. On fdu 0.8.1 (without c/cpp in supported_languages), C++ row is NOT cross-filterable
  //    and clicking it sends zero `lang=c,cpp` requests.
  const h081 = makeHarness(view, {
    reportReply: () => makeCppReport(fdu081Langs),
    graphReply: () => makeTruncatedGraph(fdu081Langs),
  });
  await h081.handle.ready;
  await flush();
  const cppRow081 = [...walk(one(h081.container, "ca-language-table"))].find(
    (node) => node.dataset?.language === "cpp",
  );
  assert.ok(cppRow081, "C++ row rendered on fdu 0.8.1");
  assert.equal(cppRow081.dataset.graphFilterable, "false");
  assert.equal(all(cppRow081, "ca-lang-filter-btn").length, 0);
  const graphReqsBefore081 = h081.requests.filter((r) => r.route === "graph").length;
  dispatch(cppRow081, "click");
  await flush();
  const cppFiltered081 = all(h081.container, "ca-active-filter").length > 0;
  const graphReqsAfter081 = h081.requests.filter((r) => r.route === "graph").length;
  assert.equal(cppFiltered081, false, "fdu 0.8.1 does not activate c-cpp filter");
  assert.equal(graphReqsAfter081, graphReqsBefore081, "fdu 0.8.1 sends zero lang=c,cpp requests");
  h081.handle.dispose();

  // 2. On fdu v2 (advertising c/cpp), C++ row IS cross-filterable and requests `lang=c,cpp`.
  const hV2 = makeHarness(view, {
    reportReply: () => makeCppReport(fduV2Langs),
    graphReply: () => makeTruncatedGraph(fduV2Langs),
  });
  await hV2.handle.ready;
  await flush();
  const cppRowV2 = [...walk(one(hV2.container, "ca-language-table"))].find(
    (node) => node.dataset?.language === "cpp",
  );
  assert.ok(cppRowV2, "C++ row rendered on fdu v2");
  assert.equal(cppRowV2.dataset.graphFilterable, "true");
  assert.equal(all(cppRowV2, "ca-lang-filter-btn").length, 1);
  dispatch(cppRowV2, "click");
  await flush();
  assert.equal(all(hV2.container, "ca-active-filter").length, 1);
  const scopedGraphReq = hV2.requests.filter((r) => r.route === "graph").at(-1);
  assert.equal(scopedGraphReq?.params.lang, "c,cpp");
  hV2.handle.dispose();

  return {
    fdu_081_cpp_filterable: false,
    fdu_081_cpp_requests_sent: graphReqsAfter081 - graphReqsBefore081,
    fdu_v2_cpp_filterable: true,
    fdu_v2_cpp_lang_param: scopedGraphReq?.params.lang ?? null,
  };
}

async function main() {
  const model = await import(pathToFileURL(path.join(pluginDir, "code-analysis-model.js")).href);
  const view = await import(pathToFileURL(path.join(pluginDir, "code-analysis-view.js")).href);
  const riverMod = await import(pathToFileURL(path.join(pluginDir, "code-river-panel.js")).href);
  const contoursMod = await import(
    pathToFileURL(path.join(pluginDir, "complexity-contours-panel.js")).href
  );
  const vizCanvas = await import(pathToFileURL(path.join(pluginDir, "viz-canvas.js")).href);
  const canvasMotion = await import(pathToFileURL(path.join(pluginDir, "canvas-motion.js")).href);
  const cycleMod = await import(pathToFileURL(path.join(pluginDir, "cycle-inspector.js")).href);

  const canvasRuntime = exerciseCanvasRuntime(vizCanvas, canvasMotion);
  const { mixedReport, cycle_inspector, ...edgeCases } = exerciseModels(model, cycleMod);
  const navigationAndTallies = await exerciseNavigationAndTallies(view, riverMod, contoursMod);
  const cppCapabilityGating = await exerciseCppCapabilityGating(view);

  const partialHarness = makeHarness(view, { reportReply: () => mixedReport });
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
    depth: "1",
    type_mix: "0",
    views: "summary,tree,code",
    include_files: "0",
  });
  assert.deepEqual(model.graphParams("/src/", init), {
    path: "src",
    ignored: "exclude",
    max_symbols_per_file: "0",
  });
  assert.deepEqual(model.historyParams("/src/"), { path: "src" });

  // Verify non-blocking report-first paint: /report paints even while /graph is still pending!
  const pendingGraph = Promise.withResolvers();
  const h = makeHarness(view, {
    graphReply: () => pendingGraph.promise,
  });
  assertUnavailable(h.container);
  await h.handle.ready;
  await flush();
  const excluded = snapshot(h.container);
  assert.equal(excluded.totals?.label, "Total");
  assert.equal(excluded.totals?.cells[0], "134", "report painted before graph settled");
  pendingGraph.resolve(recording.graph_exclude);
  h.respondGraph((params) => recording[`graph_${params.ignored ?? "exclude"}`]);
  await flush();

  // Interactive folder navigation, language cross-filtering, hotspot tabs, and Cycle Inspector.
  const folderBtn = one(h.container, "ca-folder-link");
  dispatch(folderBtn, "click");
  assert.equal(h.openedPaths.at(-1), "src");
  assert.deepEqual(h.openedTargets.at(-1), { path: "src", fragment: "code", viewId: "code" });

  const pyRow = all(h.container, "ca-row-interactive").find(
    (row) => row.dataset.language === "python",
  );
  dispatch(pyRow, "pointerenter");
  assert.ok(h.tooltipEvents.some((e) => e.type === "show" && e.html.includes("Comment density")));
  dispatch(pyRow, "click");
  assert.equal(all(h.container, "ca-active-filter").length, 1);
  dispatch(one(h.container, "ca-filter-clear"), "click");
  assert.equal(all(h.container, "ca-active-filter").length, 0);

  // Dedicated Code Cycles section starts collapsed with a summary, expands from header badge,
  // supports focus filtering, and collapses via its section disclosure trigger.
  assert.equal(one(h.container, "ca-cycle-host").hidden, false);
  assert.equal(all(h.container, "ca-cycle-inspector").length, 0);
  dispatch(one(h.container, "ca-cycle-badge"), "click");
  assert.equal(all(h.container, "ca-cycle-inspector").length, 1);
  const cycleLink = all(one(h.container, "ca-cycle-inspector"), "ca-inline-file-link")[0];
  dispatch(cycleLink, "click");
  assert.equal(h.openedPaths.at(-1), "src/a.py");
  // Focus-filter a file inside the cycle table without navigating away.
  const focusBtn = all(one(h.container, "ca-cycle-inspector"), "ca-cycle-focus-btn")[0];
  dispatch(focusBtn, "click");
  assert.equal(all(h.container, "ca-cycle-focus-bar").length, 1);
  dispatch(one(one(h.container, "ca-cycle-focus-bar"), "chip-clear"), "click");
  assert.equal(all(h.container, "ca-cycle-focus-bar").length, 0);
  // Collapse via the dedicated Code Cycles disclosure heading.
  dispatch(one(h.container, "ca-cycles-trigger"), "click");
  assert.equal(all(h.container, "ca-cycle-inspector").length, 0);
  assert.equal(one(h.container, "ca-cycle-host").hidden, false);

  // Smooth same-scope refresh keeps rendered content mounted (no blanking) and ignores
  // inventory chatter while an initial or active fetch is already in flight.
  const inFlightRefresh = Promise.withResolvers();
  h.respond(() => inFlightRefresh.promise);
  const smoothRefresh = h.handle.refresh({ path: "" });
  assert.ok(
    one(h.container, "ca-total-row").textContent.includes("134"),
    "same-scope refresh keeps rendered totals row mounted in place",
  );
  const reqCountDuringRefresh = h.requests.length;
  h.inventory(["src/a.py"]);
  h.inventory(["src/b.py"]);
  assert.equal(
    h.requests.length,
    reqCountDuringRefresh,
    "inventory chatter during an active fetch does not abort or stampede",
  );
  inFlightRefresh.resolve(recording.report_exclude);
  h.respond((params) => recording[`report_${params.ignored}`]);
  await smoothRefresh;
  await flush();

  // Switch hotspot tabs (tangle -> deps -> largest).
  const hotspotBtns = [...walk(one(h.container, "ca-hotspots"))].filter(
    (n) => n.dataset?.chipKey === "ca-hotspot-tab",
  );
  const depsBtn = hotspotBtns.find((n) => n.dataset.chipValue === "deps");
  dispatch(depsBtn, "click");
  assert.equal(all(h.container, "ca-deps-table").length, 1);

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
  assert.equal(included.totals?.label, "Total");
  assert.equal(included.totals?.cells[0], "145");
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
  assert.ok(h.requests.length > beforeSuspend, "deferred inventory refresh on resume");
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

  // Late reply from an older scope cannot replace a newer scope.
  const delayed = Promise.withResolvers();
  h.respond(() => delayed.promise);
  toggle(ignored, true);
  await flush();
  const staleSignal = h.requests.filter((r) => r.route === "report").at(-1).signal;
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

  // Dispose aborts in-flight requests and blocks late replies.
  const pendingDispose = Promise.withResolvers();
  h.respond(() => pendingDispose.promise);
  const refresh = h.handle.refresh({ path: "src" });
  await flush();
  assertUnavailable(h.container);
  h.handle.dispose();
  h.handle.dispose();
  assert.equal(h.subscribed(), false);
  const disposedText = h.container.textContent;
  pendingDispose.resolve(recording.report_exclude);
  await refresh;
  await flush();
  assert.equal(h.container.textContent, disposedText);

  console.log(
    JSON.stringify(
      {
        default_ignored: init.ignored,
        excluded,
        included,
        partial,
        edge_cases: edgeCases,
        canvas_runtime: canvasRuntime,
        cycle_inspector,
        navigation_and_tallies: navigationAndTallies,
        cpp_capability_gating: cppCapabilityGating,
        error,
        lifecycle: {
          report_first_non_blocking: true,
          clears_pending_and_failed_scope: true,
          retry_recovers: true,
          late_success_ignored: true,
          control_focus_retained: true,
          suspended_refreshes_coalesced: true,
          disposed_reply_ignored: true,
          interactive_cross_filter_and_navigation: true,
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
