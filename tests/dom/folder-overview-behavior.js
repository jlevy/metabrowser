const fs = require("node:fs");
const path = require("node:path");

const repoRoot = path.resolve(process.argv[2]);
const failures = [];
function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.hidden = false;
    this.attributes = {};
    this.listeners = {};
    this._innerHTML = "";
    this.classList = {
      toggle: (token, force) => {
        const tokens = new Set(this.className.split(/\s+/).filter(Boolean));
        if (force) {
          tokens.add(token);
        } else {
          tokens.delete(token);
        }
        this.className = [...tokens].join(" ");
      },
    };
  }
  append(...children) {
    this.children.push(...children);
  }
  replaceChildren(...children) {
    this.children = [...children];
    this._innerHTML = "";
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  addEventListener(type, listener) {
    this.listeners[type] = listener;
  }
  removeEventListener(type, listener) {
    if (this.listeners[type] === listener) {
      delete this.listeners[type];
    }
  }
  set innerHTML(value) {
    this._innerHTML = value;
  }
  get innerHTML() {
    return this._innerHTML;
  }
  closest() {
    return null;
  }
}

global.document = { createElement: (tag) => new Element(tag) };
global.window = { METABROWSER_SETTINGS: {} };

(async () => {
  const fileTotalsPanelSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/file-totals-panel.js"),
      "utf8",
    )
    .replace(/^import[\s\S]*?from\s+"[^"]+";\n/gm, "")
    .replace(/^export\s+/gm, "");
  const fileTypeSummarySource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/file-type-summary.js"),
      "utf8",
    )
    .replace(/^import[\s\S]*?from\s+"[^"]+";\n/gm, "")
    .replace(/^export\s+/gm, "");
  const overviewPanelSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/file-overview-panel.js"),
      "utf8",
    )
    .replace(/^import[\s\S]*?from\s+"[^"]+";\n/gm, "")
    .replace(/^export\s+/gm, "");
  const createFileOverviewPanel = new Function(
    `${overviewPanelSource}\nreturn createFileOverviewPanel;`,
  )();
  const fileOverviewPanel = createFileOverviewPanel({}, {}, {}, {});
  // The totals and the breakdown answer the same question at two
  // resolutions, so they are one open section rather than two the reader has
  // to get past each other.
  check(
    "totals and breakdown are one open File Overview section",
    fileOverviewPanel.label === "File Overview" && fileOverviewPanel.defaultExpanded === true,
    JSON.stringify(fileOverviewPanel),
  );
  check(
    "File Overview hides when the envelope has no dir rollup",
    fileOverviewPanel.required === false &&
      fileOverviewPanel.resolve({ path: "g1-UkVBRE1FLm1k", raw: { git_kind: "tree" } }) === null,
  );
  check(
    "File Overview hides Git dir tallies that omit sizes",
    fileOverviewPanel.resolve({
      path: "",
      raw: { git_kind: "tree", dir: { total_files: 9 } },
    }) === null,
  );
  check(
    "File Overview mounts Git dir tallies that include sizes",
    fileOverviewPanel.resolve({
      path: "",
      raw: { git_kind: "tree", dir: { total_files: 9, total_size: 100 } },
    }).key === "",
  );
  check(
    "File Overview still mounts when dir aggregates are present",
    fileOverviewPanel.resolve({
      path: "src",
      raw: { dir: { state: "complete", mtime: null } },
    }).key === "src",
  );
  check(
    "neither body registers a section of its own",
    !fileTotalsPanelSource.includes("placement:") && !fileTypeSummarySource.includes("placement:"),
  );
  const registrySource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/overview-registry.js"),
    "utf8",
  );
  const registryModule = await import(
    `data:text/javascript;base64,${Buffer.from(registrySource).toString("base64")}`
  );
  const builtInOrder = [
    { id: "folder.readme", placement: "content" },
    { id: "folder.file-overview", placement: "summary" },
    { id: "repo.recent-activity", placement: "summary", order: -5 },
    { id: "repo.pulse", placement: "summary", order: -10 },
  ].sort(registryModule.comparePanels);
  check(
    "Pulse Overview and Recent Activity precede File Overview which precedes content panels in deterministic order",
    builtInOrder.map((panel) => panel.id).join(",") ===
      "repo.pulse,repo.recent-activity,folder.file-overview,folder.readme",
  );
  const tieOrder = [
    { id: "z.panel", placement: "summary", order: 0 },
    { id: "a.panel", placement: "summary" },
    { id: "m.panel", placement: "summary", order: -5 },
  ].sort(registryModule.comparePanels);
  check(
    "panel order sorts numerically before id tie-breaking",
    tieOrder.map((panel) => panel.id).join(",") === "m.panel,a.panel,z.panel",
  );
  let badOrderRejected = 0;
  for (const badOrder of [Number.NaN, Number.POSITIVE_INFINITY, "1"]) {
    try {
      registryModule.validatePanelSpec({
        label: "Bad",
        placement: "summary",
        presentation: "surface",
        order: badOrder,
        resolve: () => null,
        mount: () => {},
      });
    } catch (error) {
      if (error instanceof TypeError) {
        badOrderRejected += 1;
      }
    }
  }
  check("panel order rejects non-finite or non-numeric values", badOrderRejected === 3);

  let badMetadataRejected = 0;
  for (const extra of [
    { sectionName: "" },
    { sectionName: 123 },
    { persistCollapsed: "yes" },
    { headingAction: { label: "", href: "/view/#pulse" } },
    { headingAction: { label: "Bad", href: "//evil.example/x" } },
    { headingAction: { label: "Bad", href: "/view/#pulse", viewId: "" } },
  ]) {
    try {
      registryModule.validatePanelSpec({
        label: "Bad",
        placement: "summary",
        presentation: "surface",
        resolve: () => null,
        mount: () => {},
        ...extra,
      });
    } catch (error) {
      if (error instanceof TypeError) {
        badMetadataRejected += 1;
      }
    }
  }
  check(
    "panel spec rejects invalid sectionName, persistCollapsed, and headingAction values",
    badMetadataRejected === 6,
    String(badMetadataRejected),
  );

  const readmePanelSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/readme-panel.js"),
    "utf8",
  );
  const readmePanelModule = await import(
    `data:text/javascript;base64,${Buffer.from(readmePanelSource).toString("base64")}`
  );
  let releaseMarkdownAssets;
  let ensuredKind = null;
  let markdownMount = null;
  const readmeMb = {
    plugins: {
      load(name) {
        ensuredKind = name;
        return new Promise((resolve) => {
          releaseMarkdownAssets = () => {
            resolve({
              mountRendered(container, context, options) {
                markdownMount = { container, context, options };
                return { dispose() {} };
              },
            });
          };
        });
      },
    },
  };
  const readmePanel = readmePanelModule.createReadmePanel(readmeMb);
  check(
    "README panel keys off a GitPath wire identity",
    JSON.stringify(readmePanelModule.resolveReadme({ raw: { readme_path: "g1-UkVBRE1FLm1k" } })) ===
      JSON.stringify({ key: "g1-UkVBRE1FLm1k", data: { path: "g1-UkVBRE1FLm1k" } }),
  );
  const readmeContainer = new Element("div");
  const readmeMount = readmePanel.mount(
    readmeContainer,
    { path: "", raw: {} },
    { path: "README.md" },
    {},
  );
  check(
    "README asks for the Markdown plugin's exports before it mounts",
    ensuredKind === "markdown" && markdownMount === null,
  );
  releaseMarkdownAssets();
  const readmeHandle = await readmeMount;
  check(
    "README mounts once the Markdown plugin's exports arrive",
    markdownMount?.container === readmeContainer &&
      markdownMount?.context?.kind === "markdown" &&
      markdownMount?.context?.path === "README.md" &&
      markdownMount?.options?.includeToc === undefined &&
      markdownMount?.options?.pagePath === "" &&
      markdownMount?.options?.printIndicator === true &&
      typeof readmeHandle?.dispose === "function",
    JSON.stringify(markdownMount),
  );

  let rollupApply = null;
  let rollupOptions = null;
  const controlListeners = [];
  const mountedControlParts = [];
  const totalsMetrics = [];
  const totalsCompositions = [];
  const summaryModelCalls = [];
  const summaryBody = new Element("div");
  summaryBody.querySelector = () => null;
  let disposedViews = 0;
  const mountFileTypeSummary = new Function(
    "disposeDistributionView",
    "mountDistributionView",
    "updateDistributionView",
    "buildFileTypeSummaryModel",
    "normalizeRollupEnvelope",
    `${fileTypeSummarySource}\nreturn mountFileTypeSummary;`,
  )(
    () => {
      disposedViews += 1;
    },
    () => ({ body: summaryBody }),
    () => {},
    (envelope, showIgnored, _formatters, _fileTypes, metric) => {
      if (envelope?.incompatible) {
        throw new TypeError("registry mismatch");
      }
      summaryModelCalls.push({ showIgnored, metric });
      return { state: envelope ? "ready" : "pending", metric };
    },
    (raw) => raw,
  );
  const summaryMb = {
    countClass: () => "",
    errors: { classifyRequestError: () => ({ retryable: true }) },
    fileTypeIcon: () => "",
    fileTypes: {},
    directoryTotals: {
      subscribe: () => () => {},
    },
    filters: {
      get: () => ({ showIgnored: true }),
      subscribe: () => () => {},
    },
    formatFileCount: String,
    formatInteger: String,
    formatSize: String,
    sizeClass: () => "",
    viewState: {
      isActive: () => true,
      subscribeActive: () => () => {},
    },
    watchRollup(_path, options, apply) {
      rollupOptions = options;
      rollupApply = apply;
      return { dispose() {}, refresh: async () => {}, stale: () => false };
    },
  };
  const summaryPalette = { classFor: () => "", styleFor: () => "", paint() {} };
  let projectedRollup;
  const projectionListeners = [];
  const projectionPool = {
    acquire: () => ({
      publish(value) {
        projectedRollup = value;
        for (const listener of [...projectionListeners]) {
          listener(value);
        }
      },
      subscribe(listener) {
        projectionListeners.push(listener);
        if (projectedRollup !== undefined) {
          listener(projectedRollup);
        }
        return () => {
          const index = projectionListeners.indexOf(listener);
          if (index !== -1) {
            projectionListeners.splice(index, 1);
          }
        };
      },
      release() {},
    }),
  };
  let sharedControlsState = { metric: "size", includeIgnored: false };
  const summaryControls = {
    get: () => sharedControlsState,
    mount(_container, parts) {
      mountedControlParts.push(parts);
      return () => {};
    },
    subscribe(listener) {
      controlListeners.push(listener);
      listener(sharedControlsState);
      return () => {
        const index = controlListeners.indexOf(listener);
        if (index !== -1) {
          controlListeners.splice(index, 1);
        }
      };
    },
  };
  // How many arguments the panel hands the composition builder. Show ignored
  // is not one of them: the three totals rows are fixed populations, so the
  // checkbox must not be able to reach them.
  const totalsCompositionArity = [];
  const mountFileTotalsPanel = new Function(
    "buildFolderTotalsComposition",
    "mountFolderTotalsView",
    "normalizeFolderTotals",
    `${fileTotalsPanelSource}\nreturn mountFileTotalsPanel;`,
  )(
    (...args) => {
      totalsCompositionArity.push(args.length);
      const [envelope, , metric] = args;
      return envelope?.totals
        ? {
            metric,
            all: { value: 10, segments: [] },
            files: { value: 8, segments: [] },
            ignored: { value: 2, segments: [] },
          }
        : null;
    },
    (_container, _totals, _mb, metric) => {
      totalsMetrics.push(metric);
      return {
        dispose() {},
        update() {},
        updateComposition(composition) {
          totalsCompositions.push(composition);
        },
        updateMetric(nextMetric) {
          totalsMetrics.push(nextMetric);
        },
      };
    },
    (raw) => raw || { state: "pending" },
  );
  const panelContext = {
    path: "",
    raw: {
      dir: {
        total_files: 10,
        total_size: 100,
        unignored_files: 8,
        unignored_size: 80,
      },
    },
  };
  mountFileTotalsPanel(
    new Element("div"),
    panelContext,
    summaryMb,
    summaryPalette,
    projectionPool,
    summaryControls,
    {},
  );
  const summaryMount = mountFileTypeSummary(
    new Element("div"),
    panelContext,
    summaryMb,
    summaryPalette,
    projectionPool,
    summaryControls,
    {},
  );
  // The bodies no longer mount controls at all; the section above them owns
  // one row carrying both halves, so the measure and the gitignore switch
  // cannot end up in two places each silently moving the other's numbers.
  check(
    "neither body mounts a control row of its own",
    mountedControlParts.length === 0 && totalsMetrics[0] === "size",
    JSON.stringify({ mountedControlParts, totalsMetrics }),
  );
  function publishControls(nextState) {
    sharedControlsState = nextState;
    for (const listener of [...controlListeners]) {
      listener(sharedControlsState);
    }
  }
  const totalsUpdatesBeforeScopeChange = totalsMetrics.length;
  publishControls({ metric: "size", includeIgnored: true });
  check(
    "Show ignored changes the distribution population but never the totals rows",
    totalsMetrics.length === totalsUpdatesBeforeScopeChange &&
      summaryModelCalls.at(-1).showIgnored === true &&
      summaryModelCalls.at(-1).metric === "size" &&
      totalsCompositionArity.every((count) => count === 3),
    JSON.stringify({ totalsMetrics, summaryModelCalls, totalsCompositionArity }),
  );
  publishControls({ metric: "files", includeIgnored: true });
  check(
    "metric changes update totals and the breakdown together",
    totalsMetrics.at(-1) === "files" && summaryModelCalls.at(-1).metric === "files",
    JSON.stringify({ totalsMetrics, summaryModelCalls }),
  );
  try {
    rollupApply({ incompatible: true, breakdown: null, families: [], tallies: [] });
  } catch (error) {
    rollupOptions.onError(error);
  }
  check(
    "an incompatible first rollup replaces the pending skeleton with an error",
    summaryBody.innerHTML.includes("Could not display file types for this folder."),
    summaryBody.innerHTML,
  );
  rollupApply({
    indexStatus: "done",
    totals: { allFiles: 10, unignoredFiles: 8 },
    groups: [],
    specialTypes: null,
  });
  check(
    "the breakdown projects its completed rollup into the totals without another watcher",
    totalsCompositions.at(-1)?.metric === "files" &&
      totalsCompositions.at(-1)?.files.value === 8 &&
      projectedRollup?.indexStatus === "done",
    JSON.stringify({ totalsCompositions, projectedRollup }),
  );
  summaryMount.dispose();
  summaryMount.dispose();
  check(
    "disposing the breakdown releases its view once",
    disposedViews === 1,
    `disposed ${disposedViews} views`,
  );

  const source = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/overview.js"),
    "utf8",
  );
  const module = await import(
    `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
  );
  let contextListener = null;
  let activeListener = null;
  let updateCount = 0;
  let updateShouldFail = false;
  let disposeCount = 0;
  let summaryMountSignal = null;
  const printStates = [];
  const envelope = { kind: "folder", path: "src", readme_path: "src/README.md" };
  const mb = {
    errors: {
      isAbortError: (error) => error?.name === "AbortError",
      classifyRequestError: () => ({ message: "Panel failed.", retryable: true }),
    },
    folderContext: {
      subscribe(_path, listener) {
        contextListener = listener;
        listener(envelope);
        return () => {
          contextListener = null;
        };
      },
    },
    viewState: {
      isActive: () => true,
      subscribeActive(_container, listener) {
        activeListener = listener;
        listener(true);
        return () => {
          activeListener = null;
        };
      },
    },
    setViewPrintState(_container, state) {
      printStates.push(state);
    },
  };
  /** @type {() => void} */
  let releaseDetails = () => {};
  const descriptors = [
    {
      id: "folder.file-overview",
      label: "File Overview",
      placement: "summary",
      presentation: "surface",
      collapsible: true,
      defaultExpanded: true,
      required: true,
      printable: false,
      resolve: (context) => ({ key: context.path, data: "summary" }),
      mount(container, _context, _data, options) {
        container.innerHTML = "summary";
        summaryMountSignal = options.signal;
        return {
          dispose: () => (disposeCount += 1),
          update() {
            updateCount += 1;
            if (updateShouldFail) {
              throw new Error("update failed");
            }
          },
        };
      },
    },
    // A second summary panel that starts closed, so the composer's handling of
    // defaultExpanded is exercised. Synthetic: the built-in summary panel is
    // one section now.
    {
      id: "example.details",
      label: "Details",
      placement: "summary",
      presentation: "surface",
      collapsible: true,
      defaultExpanded: false,
      required: true,
      printable: false,
      resolve: (context) => ({ key: context.path, data: "breakdown" }),
      mount(container) {
        container.innerHTML = "breakdown";
        // Its data comes a moment later, and it holds the Overview's first paint for it.
        return {
          dispose() {},
          ready: new Promise((resolve) => {
            releaseDetails = resolve;
          }),
        };
      },
    },
    {
      id: "folder.readme",
      label: "README",
      placement: "content",
      presentation: "document",
      printable: true,
      resolve: () => null,
      mount() {
        throw new Error("optional null panel must not mount");
      },
    },
    {
      id: "example.license",
      label: "License",
      placement: "supplemental",
      presentation: "surface",
      printable: true,
      resolve: () => Promise.resolve({ key: "license", data: "MIT" }),
      mount(container, _context, data) {
        container.innerHTML = data;
        return { dispose: () => (disposeCount += 1) };
      },
    },
  ];
  const container = new Element("div");
  const handle = module.mountOverview(container, { path: "src", raw: envelope }, mb, {
    listPanels: () => descriptors,
  });
  check("overview declares initial readiness", handle.ready instanceof Promise);
  let overviewReady = false;
  void handle.ready.then(() => {
    overviewReady = true;
  });
  for (let turn = 0; turn < 10; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
  check("the Overview's first paint waits for a panel that holds it", overviewReady === false);
  releaseDetails();
  await handle.ready;
  const stack = container.children[0];
  check(
    "deterministic slots",
    stack.children.map((slot) => slot.dataset.panelId).join(",") ===
      "folder.file-overview,example.details,folder.readme,example.license",
  );
  check(
    "panels receive visible headings",
    stack.children.map((slot) => slot.children[0].children[0].textContent).join(",") ===
      "File Overview,Details,README,License",
  );
  check(
    "panel headings use a shared semantic level",
    stack.children.every((slot) => slot.children[0].tagName === "H2"),
  );
  check(
    "collapsible panel headings expose their requested default state",
    stack.children.every((slot, index) => {
      const button = slot.children[0].children[0];
      const expectedExpanded = index === 1 ? "false" : "true";
      return (
        button.tagName === "BUTTON" &&
        button.className.includes("section-disclosure-trigger") &&
        button.attributes["aria-expanded"] === expectedExpanded &&
        button.attributes["aria-controls"] === slot.children[1].attributes.id &&
        slot.attributes["aria-labelledby"] === button.attributes.id
      );
    }),
  );
  check(
    "a panel declaring defaultExpanded false starts collapsed",
    stack.children[1].children[1].className.includes("folder-overview-panel-body-collapsed"),
  );
  check("optional panel hidden", stack.children[2].hidden === true);
  check("synthetic panel mounted", stack.children[3].children[1].innerHTML === "MIT");
  check(
    "print aggregation",
    printStates.some((state) => state.printable === true),
  );

  const filesToggle = stack.children[0].children[0].children[0];
  const filesBody = stack.children[0].children[1];
  const filesPanel = stack.children[0];
  filesToggle.listeners.click();
  check(
    "overview panels collapse",
    filesBody.className.includes("folder-overview-panel-body-collapsed"),
  );
  // The panel carries the state too, because the heading's rule and trailing
  // space are dropped while there is no body under them (see overview.css).
  check(
    "the collapsed panel is marked for its heading styling",
    filesPanel.className.includes("folder-overview-panel-collapsed"),
    filesPanel.className,
  );
  check(
    "collapsed state is announced",
    filesToggle.attributes["aria-expanded"] === "false",
    filesToggle.attributes["aria-expanded"],
  );
  check("collapse preserves the mounted panel", disposeCount === 0, String(disposeCount));
  filesToggle.listeners.click();
  check(
    "overview panels reopen",
    !filesBody.className.includes("folder-overview-panel-body-collapsed"),
  );
  check(
    "reopening restores the expanded heading styling",
    !filesPanel.className.includes("folder-overview-panel-collapsed"),
    filesPanel.className,
  );
  check(
    "expanded state is announced",
    filesToggle.attributes["aria-expanded"] === "true",
    filesToggle.attributes["aria-expanded"],
  );

  filesPanel.hidden = true;
  contextListener({ ...envelope, readme_search_truncated: true });
  await new Promise((resolve) => setImmediate(resolve));
  check("same-key update", updateCount === 1, String(updateCount));
  check("same-key update keeps the mounted panel active", summaryMountSignal.aborted === false);
  check(
    "same-key update preserves a self-hidden panel slot",
    filesPanel.hidden === true,
    String(filesPanel.hidden),
  );
  filesPanel.hidden = false;
  activeListener(false);
  contextListener({ ...envelope, readme_search_truncated: false });
  await new Promise((resolve) => setImmediate(resolve));
  check("inactive context gated", updateCount === 1, String(updateCount));
  activeListener(true);
  await new Promise((resolve) => setImmediate(resolve));
  check("stale context reconciled", updateCount === 2, String(updateCount));

  updateShouldFail = true;
  contextListener({ ...envelope, readme_search_truncated: true });
  await new Promise((resolve) => setImmediate(resolve));
  check("failed update disposes old mount", disposeCount === 1, String(disposeCount));
  check("failed update aborts the mounted panel", summaryMountSignal.aborted === true);
  check(
    "failed update renders panel error",
    stack.children[0].children[1].children[0].attributes.role === "alert",
  );

  handle.dispose();
  handle.dispose();
  check("handles disposed exactly once", disposeCount === 2, String(disposeCount));
  check("subscriptions disposed", contextListener === null && activeListener === null);
  check(
    "disclosure listeners disposed",
    stack.children.every((slot) => !slot.children[0].children[0].listeners.click),
  );

  // Verify `sectionName`, `persistCollapsed` (independent persisted state across remounts),
  // and right-aligned sibling `headingAction` links inside `.section-heading`.
  const persistedPrefs = new Map();
  const actionNavCalls = [];
  const prefMb = {
    ...mb,
    prefs: {
      get: (key, fallback) => (persistedPrefs.has(key) ? persistedPrefs.get(key) : fallback),
      set: (key, value) => {
        persistedPrefs.set(key, structuredClone(value));
        return true;
      },
    },
    navigation: {
      open: (target, opts) => {
        actionNavCalls.push({ target, opts });
        return Promise.resolve();
      },
      openRoute: (href) => {
        actionNavCalls.push({ route: href });
        return true;
      },
    },
  };
  const siblingDescriptors = [
    {
      id: "repo.pulse",
      label: "Pulse Overview",
      sectionName: "pulse-overview",
      placement: "summary",
      presentation: "surface",
      collapsible: true,
      defaultExpanded: true,
      persistCollapsed: true,
      headingAction: {
        label: "Full pulse",
        href: "/view/#pulse",
        viewId: "pulse",
        className: "repo-pulse-full-pulse",
      },
      resolve: () => ({ key: "root", data: null }),
      mount(body) {
        body.innerHTML = "pulse";
        return { dispose() {} };
      },
    },
    {
      id: "repo.recent-activity",
      label: "Recent Activity",
      sectionName: "recent-activity",
      placement: "summary",
      presentation: "surface",
      collapsible: true,
      defaultExpanded: true,
      persistCollapsed: true,
      headingAction: {
        label: "All activity",
        href: "/view/#activity",
        viewId: "activity",
        className: "repo-pulse-all-activity",
      },
      resolve: () => ({ key: "root", data: null }),
      mount(body) {
        body.innerHTML = "activity";
        return { dispose() {} };
      },
    },
  ];
  const siblingHost1 = new Element("div");
  const siblingHandle1 = module.mountOverview(siblingHost1, { path: "", raw: envelope }, prefMb, {
    listPanels: () => siblingDescriptors,
  });
  await siblingHandle1.ready;
  const siblingStack1 = siblingHost1.children[0];
  const pulseSlot1 = siblingStack1.children[0];
  const recentSlot1 = siblingStack1.children[1];
  check(
    "sibling slots carry data-section and top-level sibling structure",
    pulseSlot1.dataset.section === "pulse-overview" &&
      recentSlot1.dataset.section === "recent-activity" &&
      siblingStack1.children.length === 2,
  );
  const pulseHeading1 = pulseSlot1.children[0];
  const recentHeading1 = recentSlot1.children[0];
  const pulseAction1 = pulseHeading1.children[1];
  const recentAction1 = recentHeading1.children[1];
  check(
    "heading actions render as real sibling links outside the toggle button",
    pulseAction1?.tagName === "A" &&
      pulseAction1.attributes.href === "/view/#pulse" &&
      !Object.hasOwn(pulseAction1.attributes, "data-view-link") &&
      pulseAction1.textContent === "Full pulse" &&
      pulseHeading1.children[0].children.length === 0 &&
      recentAction1?.tagName === "A" &&
      recentAction1.attributes.href === "/view/#activity" &&
      !Object.hasOwn(recentAction1.attributes, "data-view-link") &&
      recentAction1.textContent === "All activity" &&
      recentHeading1.children[0].children.length === 0,
  );
  const makeMouse = (extra = {}) => ({
    button: 0,
    metaKey: false,
    ctrlKey: false,
    shiftKey: false,
    altKey: false,
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
    ...extra,
  });
  const pulseClick = makeMouse();
  pulseAction1.listeners.click(pulseClick);
  const recentClick = makeMouse();
  recentAction1.listeners.click(recentClick);
  const modClick = makeMouse({ metaKey: true });
  recentAction1.listeners.click(modClick);
  check(
    "heading action links route primary clicks in place and leave modified clicks native",
    pulseClick.defaultPrevented === true &&
      recentClick.defaultPrevented === true &&
      modClick.defaultPrevented === false &&
      JSON.stringify(actionNavCalls) ===
        JSON.stringify([
          { target: { path: "" }, opts: { viewId: "pulse" } },
          { target: { path: "" }, opts: { viewId: "activity" } },
        ]),
    JSON.stringify(actionNavCalls),
  );
  // Collapse Pulse Overview only; Recent Activity remains expanded; remount preserves both!
  pulseHeading1.children[0].listeners.click();
  check(
    "collapsing Pulse Overview leaves Recent Activity expanded",
    pulseHeading1.children[0].attributes["aria-expanded"] === "false" &&
      recentHeading1.children[0].attributes["aria-expanded"] === "true",
  );
  siblingHandle1.dispose();
  check(
    "disposing sibling slots detaches both toggle and heading action listeners",
    !pulseHeading1.children[0].listeners.click &&
      !pulseAction1.listeners.click &&
      !recentHeading1.children[0].listeners.click &&
      !recentAction1.listeners.click,
  );
  const siblingHost2 = new Element("div");
  const siblingHandle2 = module.mountOverview(siblingHost2, { path: "", raw: envelope }, prefMb, {
    listPanels: () => siblingDescriptors,
  });
  await siblingHandle2.ready;
  const siblingStack2 = siblingHost2.children[0];
  check(
    "persisted collapsed state survives remount independently per panel",
    siblingStack2.children[0].children[0].children[0].attributes["aria-expanded"] === "false" &&
      siblingStack2.children[0].className.includes("folder-overview-panel-collapsed") &&
      siblingStack2.children[1].children[0].children[0].attributes["aria-expanded"] === "true" &&
      !siblingStack2.children[1].className.includes("folder-overview-panel-collapsed"),
  );
  siblingHandle2.dispose();

  // Subfolder headingAction regression: viewId navigation passes live active `context.path`
  // (including across context updates) rather than hardcoding root `""`.
  const subActionCalls = [];
  let subContextListener = null;
  const subMb = {
    ...prefMb,
    folderContext: {
      subscribe(_path, listener) {
        subContextListener = listener;
        return () => {
          subContextListener = null;
        };
      },
    },
    navigation: {
      open: (target, opts) => {
        subActionCalls.push({ target, opts });
        return Promise.resolve();
      },
      openRoute: (href) => {
        subActionCalls.push({ route: href });
        return true;
      },
    },
  };
  const subHost = new Element("div");
  const subHandle = module.mountOverview(
    subHost,
    { path: "sub/dir", raw: { ...envelope, path: "sub/dir" } },
    subMb,
    {
      listPanels: () => [
        {
          id: "sub.summary",
          label: "Sub Summary",
          placement: "summary",
          presentation: "surface",
          collapsible: true,
          headingAction: {
            label: "Open treemap",
            href: "/view/sub/dir#treemap",
            viewId: "treemap",
          },
          resolve: () => ({ key: "sub", data: null }),
          mount(body) {
            body.innerHTML = "sub";
            return { dispose() {} };
          },
        },
      ],
    },
  );
  await subHandle.ready;
  const subActionLink = subHost.children[0].children[0].children[0].children[1];
  subActionLink.listeners.click(makeMouse());
  subContextListener?.({ ...envelope, path: "sub/other" });
  await new Promise((resolve) => setImmediate(resolve));
  subActionLink.listeners.click(makeMouse());
  check(
    "subfolder headingAction passes live active context.path on viewId navigation",
    JSON.stringify(subActionCalls) ===
      JSON.stringify([
        { target: { path: "sub/dir" }, opts: { viewId: "treemap" } },
        { target: { path: "sub/other" }, opts: { viewId: "treemap" } },
      ]),
    JSON.stringify(subActionCalls),
  );
  subHandle.dispose();

  if (failures.length) {
    console.error(`folder overview FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  console.log("folder overview OK");
})();
