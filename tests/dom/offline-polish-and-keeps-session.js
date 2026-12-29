// Browserless JS session covering Client Keeps Unification (R28) and Offline Visual /
// Asset Polish (R31) against unmodified production JavaScript modules:
//
// 1. `diff/index.js`: `view=types` client keep (`documentTypeCounts`) sharing in-flight
//    and cached reads across `typeCounts` and Changes toolbars, `resolvePrefetchView`
//    matching saved `diff.show` / `github.docs.show` preferences, and continuing past a
//    single unreadable file during `prefetchMarkdown`.
// 2. `static/app.js`: `startHoverPrefetch` storing `ETag` into `fileETags` alongside
//    `fileCache` so later conditional reads revalidate with `304`.
// 3. `static/plugin-sdk-views.js`: `loadLinkCards` bounded cooldown retry + `"online"`
//    recovery, and `actorIdentity` offline / `BLOCK_REMOTE_IMAGES` / error `personGlyph()`
//    fallback without firing external avatar image requests.
// 4. `static/link-previews.js`: `loadStateGlyphs` bounded cooldown retry + `"online"`
//    recovery.
// 5. `static/inert-html.js`: offline remote image fallback (`imageFallback`) and broken
//    kept `<img>` `error` replacement without breaking served local images.
// 6. `builtin_plugins/github/stack-page.js`: `documentComparisons` caching for whole and
//    Docs stack comparisons, idle Docs + first-screen rendered Markdown prefetch, and
//    clearing `docsFor` on failure.
// 7. `builtin_plugins/github/comparison-prefetch.js` + `pulls-panel.js`: `pull-size`
//    bounded LRU + in-flight joining keep (`createPullSizeKeep`, `documentPullSizes`,
//    `pullSizeLoader`), `createComparisonWarmer` size warming, and `prepareVisible`
//    respecting outage/rate-limit holds across scrolling.
// 8. `builtin_plugins/github/guided-review.js`: calm inline notice with a single `Retry`
//    button via `mb.renderInlineNotice` (zero inline `Details` toggles) on transient
//    guide and step load failures, recovering cleanly when `Retry` is clicked.
// 9. `builtin_plugins/markdown/print-ready.js`: `loadImagesForPrint` skipping uncached
//    remote `http://`/`https://` images when `navigator.onLine === false` while still
//    loading local served images.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { registerHooks } = require("node:module");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { withOperationalRequests } = require("./operational-requests-fixture.js");
const { createSdkSandbox, linkCardRegistration } = require("./sdk-sandbox.js");
const {
  Element,
  recorded,
  root: repoRoot,
  settle,
} = require("./github-pull-page-mount-behavior.js");
const { agesFrom, refHelpers } = require("./sdk-ref-fixture.js");

const staticRoot = path.join(repoRoot, "src/metabrowser/static");
const githubRoot = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");
const diffRoot = path.join(repoRoot, "src/metabrowser/builtin_plugins/diff");
const markdownRoot = path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown");

const PERSON_GLYPH_PATTERN =
  /^<svg [^>]+><path d="M17\.925 20\.056a6 6 0 0 0-11\.851\.001"\/><circle cx="12" cy="11" r="4"\/><circle cx="12" cy="12" r="10"\/><\/svg>$/;

/** Extract one top-level function verbatim from `static/app.js`. */
function extractAppFunction(source, name) {
  const match = new RegExp(`\\nfunction ${name}\\(`).exec(source);
  assert.ok(match, `app.js function ${name} not found`);
  const start = match.index + 1;
  const end = source.indexOf("\n}\n", start);
  assert.ok(end > start, `app.js function ${name} closing brace not found`);
  return source.slice(start, end + 2);
}

/**
 * Scenario 1 & 2: `diff/index.js` `view=types` keep, `documentRendered` view-setting
 * match, and continuing past a single unreadable file.
 */
async function testDiffTypeCountsAndRenderedPrefetch() {
  const diffAnswer = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/diff-view-file-responses.json"), "utf8"),
  ).commit.body;
  const prefsMap = new Map();
  /** @type {Array<{plugin: string, hook: string, params: Record<string, string>}>} */
  const fetches = [];
  let failTypes = false;
  let failFileId = null;
  let typeReads = 0;
  let registeredDiff = null;
  const tree = require("./changed-files-tree-fixture.js").changedFilesTree();

  const prevWindow = globalThis.window;
  globalThis.window = {
    METABROWSER_SETTINGS: { BUILD_TAG: "build-r28", STORE_TAG: "store-r28" },
    metabrowser: {
      prefs: {
        get: (key, fallback) => (prefsMap.has(key) ? prefsMap.get(key) : fallback),
        set: (key, value) => prefsMap.set(key, value),
      },
      plugins: { load: async () => ({}) },
      loadChangedFilesTree: async () => tree,
      registerView(_kind, _name, spec) {
        registeredDiff = spec;
      },
      async fetchPluginData(plugin, hook, params) {
        fetches.push({ plugin, hook, params: { ...params } });
        if (params.view === "types") {
          typeReads += 1;
          if (failTypes) {
            throw new Error("transient type counts error");
          }
          return { type_presets: [["docs", 2]], truncated: false };
        }
        if (hook === "pull-rendered-diff") {
          if (params.file === failFileId) {
            throw new Error("unreadable markdown file");
          }
          return { status: "ready", view: params.view ?? "concise", blocks: [] };
        }
        return structuredClone(diffAnswer);
      },
    },
  };

  try {
    const diffMod = await import(pathToFileURL(path.join(diffRoot, "index.js")).href);
    const renderedKeepMod = await import(
      pathToFileURL(path.join(diffRoot, "rendered-keep.js")).href
    );
    diffMod.documentTypeCounts.clear();
    renderedKeepMod.documentRendered.clear();
    assert.ok(registeredDiff, "diff view registered");

    const comparison = {
      left: "base-oid",
      right: "head-oid",
      base_policy: "merge_base",
      route: "/api/plugin/github/pull-comparison?number=7&left=base-oid&right=head-oid&store=s1",
      rendered_route:
        "/api/plugin/github/pull-rendered-diff?number=7&left=base-oid&right=head-oid&store=s1",
    };

    // Failed `view=types` read is not kept and retries cleanly on the next call.
    failTypes = true;
    await assert.rejects(() => registeredDiff.typeCounts(comparison));
    assert.equal(typeReads, 1);
    assert.equal(diffMod.documentTypeCounts.snapshot().kept.length, 0);

    // Concurrent `typeCounts` calls join one in-flight request; later revisit hits the keep
    // even when transport would fail offline.
    failTypes = false;
    const [firstCounts, joinedCounts] = await Promise.all([
      registeredDiff.typeCounts(comparison),
      registeredDiff.typeCounts(comparison),
    ]);
    assert.equal(typeReads, 1 + 1, "concurrent callers shared one view=types request");
    assert.deepEqual(firstCounts, joinedCounts);

    failTypes = true;
    const offlineCounts = await registeredDiff.typeCounts(comparison);
    assert.deepEqual(offlineCounts, firstCounts);
    assert.equal(typeReads, 2, "kept view=types served offline without refetch");

    // Saved view preferences drive `prefetchMarkdown` view selection.
    assert.equal(diffMod.resolvePrefetchView("concise"), "concise");
    assert.equal(diffMod.resolvePrefetchView("prefer-full"), "prefer-full");
    prefsMap.set("diff.show", "full");
    assert.equal(diffMod.resolvePrefetchView("concise"), "full");
    prefsMap.set("github.docs.show", "diff");
    assert.equal(diffMod.resolvePrefetchView("prefer-full"), "concise");
    prefsMap.set("github.docs.show", "excerpt");
    assert.equal(diffMod.resolvePrefetchView("prefer-full"), "concise");

    const twoDocs = {
      manifest: {
        files: [
          {
            id: "doc-1",
            availability: "ready",
            status: "modified",
            old: { entry_type: "file", path: "docs/a.md" },
            new: { entry_type: "file", path: "docs/a.md" },
          },
          {
            id: "doc-2",
            availability: "ready",
            status: "modified",
            old: { entry_type: "file", path: "docs/b.md" },
            new: { entry_type: "file", path: "docs/b.md" },
          },
        ],
      },
    };

    // With `diff.show = "full"`, Changes prefetch asks for `view: "full"`, and a failure on
    // `doc-1` continues to prefetch `doc-2` into `documentRendered`.
    fetches.length = 0;
    failFileId = "doc-1";
    await registeredDiff.prefetchMarkdown(comparison, twoDocs, new AbortController().signal);
    const changesRequests = fetches.filter((entry) => entry.hook === "pull-rendered-diff");
    assert.deepEqual(
      changesRequests.map((entry) => [entry.params.file, entry.params.view]),
      [
        ["doc-1", "full"],
        ["doc-2", "full"],
      ],
      "single-file failure continued to doc-2 with saved diff.show=full view",
    );
    assert.equal(
      renderedKeepMod.documentRendered.snapshot().kept.length,
      1,
      "doc-2 answer kept in documentRendered",
    );

    // With `github.docs.show = "excerpt"`, Docs prefetch asks for `view: "concise"`.
    fetches.length = 0;
    failFileId = null;
    await registeredDiff.prefetchMarkdown(
      comparison,
      twoDocs,
      new AbortController().signal,
      "prefer-full",
    );
    const docsRequests = fetches.filter((entry) => entry.hook === "pull-rendered-diff");
    assert.deepEqual(
      docsRequests.map((entry) => [entry.params.file, entry.params.view]),
      [
        ["doc-1", "concise"],
        ["doc-2", "concise"],
      ],
      "Docs prefetch matched saved github.docs.show=excerpt -> concise",
    );

    // An aborted page signal stops immediately without fetching remaining files.
    fetches.length = 0;
    const aborted = new AbortController();
    aborted.abort();
    await registeredDiff.prefetchMarkdown(comparison, twoDocs, aborted.signal, "concise");
    assert.equal(fetches.length, 0);

    return {
      typeReads,
      changesPrefetchViews: changesRequests.map((entry) => entry.params.view),
      docsPrefetchViews: docsRequests.map((entry) => entry.params.view),
    };
  } finally {
    globalThis.window = prevWindow;
  }
}

/**
 * Scenario 3: `static/app.js` `startHoverPrefetch` persists `ETag` into `fileETags`.
 */
async function testHoverPrefetchSavesEtag() {
  const appSource = fs.readFileSync(path.join(staticRoot, "app.js"), "utf8");
  const fnSource = extractAppFunction(appSource, "startHoverPrefetch");
  const responses = new Map([
    [
      "/api/file?path=README.md",
      {
        ok: true,
        headers: new Map([["etag", '"hover-etag-1"']]),
        json: async () => ({ path: "README.md", kind: "markdown", content: "# Hi" }),
      },
    ],
    [
      "/api/file?path=plain.txt",
      {
        ok: true,
        headers: new Map(),
        json: async () => ({ path: "plain.txt", kind: "text", content: "hello" }),
      },
    ],
  ]);

  const context = {
    AbortController,
    Map,
    Set,
    encodeURIComponent,
    FILE_PREFETCH_MAX_CONCURRENT: 2,
    CACHE_MAX: 32,
    ETAG_REVALIDATE_MAX: 32,
    fileCache: new Map(),
    fileETags: new Map(),
    fileNeedsRevalidate: new Set(),
    activeFiles: new Set(),
    currentPath: "",
    warmMarkdownHoverRender: () => {},
    hoverPrefetchInFlight: 0,
    hoverPrefetchController: null,
    hoverPrefetchPath: "",
    hoverPrefetchPromise: null,
    _perf: { measureAsync: (_name, fn) => fn() },
    responsePerfMeta: () => ({}),
    evictFileCacheMetadata: (key) => context.fileETags.delete(key),
    cachePut(map, key, value) {
      map.set(key, value);
    },
    boundMapSize(map, limit) {
      while (map.size > limit) {
        map.delete(map.keys().next().value);
      }
    },
    fetch: async (url) => {
      const hit = responses.get(url);
      if (!hit) {
        return { ok: false, headers: { get: () => null } };
      }
      return {
        ok: hit.ok,
        headers: { get: (name) => hit.headers.get(name.toLowerCase()) ?? null },
        json: hit.json,
      };
    },
  };
  vm.createContext(context);
  vm.runInContext(fnSource, context, { filename: "app.js (startHoverPrefetch)" });

  context.startHoverPrefetch("README.md");
  await context.hoverPrefetchPromise;
  assert.equal(context.fileCache.get("README.md")?.content, "# Hi");
  assert.equal(context.fileETags.get("README.md"), '"hover-etag-1"');

  context.startHoverPrefetch("plain.txt");
  await context.hoverPrefetchPromise;
  assert.equal(context.fileCache.get("plain.txt")?.content, "hello");
  assert.equal(context.fileETags.has("plain.txt"), false);

  return {
    cachedPaths: [...context.fileCache.keys()],
    savedEtag: context.fileETags.get("README.md"),
  };
}

/**
 * Scenario 4 & 5: `loadLinkCards` (`plugin-sdk-views.js`) and `loadStateGlyphs`
 * (`link-previews.js`) bounded cooldown retries and `"online"` event recovery.
 */
async function testLinkCardsAndStateGlyphCooldownRetries() {
  // Part A: `loadLinkCards` in `plugin-sdk-views.js`
  async function runLinkCardsRecovery(triggerOnline) {
    let now = 0;
    let loadAttempts = 0;
    let shouldFail = true;
    const windowListeners = new Map();
    const registeredInBundle = [];

    class MiniEl {
      constructor(tag, attrs = {}) {
        this.nodeType = 1;
        this.tagName = tag.toUpperCase();
        this.parentNode = null;
        this.childNodes = [];
        this.listeners = new Map();
        this.attributes = new Map(Object.entries(attrs));
      }
      append(...nodes) {
        for (const node of nodes) {
          if (typeof node === "string") {
            this.childNodes.push({
              nodeType: 3,
              nodeValue: node,
              textContent: node,
              parentNode: this,
            });
          } else {
            node.parentNode = this;
            this.childNodes.push(node);
          }
        }
      }
      get textContent() {
        return this.childNodes.map((child) => child.textContent ?? "").join("");
      }
      get lastElementChild() {
        return this.childNodes.findLast((node) => node.nodeType === 1) ?? null;
      }
      getAttribute(name) {
        return this.attributes.get(name) ?? null;
      }
      setAttribute(name, value) {
        this.attributes.set(name, String(value));
      }
      hasAttribute(name) {
        return this.attributes.has(name);
      }
      removeAttribute(name) {
        this.attributes.delete(name);
      }
      querySelectorAll() {
        return [];
      }
      contains(other) {
        for (let at = other; at; at = at.parentNode) {
          if (at === this) {
            return true;
          }
        }
        return false;
      }
      addEventListener(type, fn) {
        const list = this.listeners.get(type) ?? [];
        list.push(fn);
        this.listeners.set(type, list);
      }
      removeEventListener(type, fn) {
        this.listeners.set(
          type,
          (this.listeners.get(type) ?? []).filter((each) => each !== fn),
        );
      }
      dispatch(type, event) {
        for (const fn of [...(this.listeners.get(type) ?? [])]) {
          fn(event);
        }
      }
    }

    const doc = new MiniEl("document");
    doc.baseURI = "http://127.0.0.1:8000/view/README.md";
    doc.createElement = (tag) => new MiniEl(tag);

    const sandbox = createSdkSandbox({
      document: doc,
      performance: { now: () => now },
      console: { warn() {} },
      addEventListener(type, fn) {
        const list = windowListeners.get(type) ?? [];
        list.push(fn);
        windowListeners.set(type, list);
      },
      removeEventListener() {},
    });
    sandbox.metabrowser.ensureAsset = async (name) => {
      assert.equal(name, "link-previews");
      loadAttempts += 1;
      if (shouldFail) {
        throw new TypeError("offline");
      }
      sandbox.MetabrowserLinkPreviews = {
        register(_root, anchor, target) {
          registeredInBundle.push({ anchor, target });
          return true;
        },
        rest() {},
        forget() {},
        dispose() {},
      };
    };

    const rootEl = new MiniEl("div");
    const linkEl = new MiniEl("a", { href: "/view/docs/guide.md", title: "How to start" });
    linkEl.append("Guide");
    rootEl.append(linkEl);

    const target = {
      kind: "view",
      target: { path: "docs/guide.md" },
      localization: "revision",
    };
    assert.equal(
      sandbox.metabrowser.previewLink(rootEl, linkEl, target, { authorTitle: "How to start" }),
      true,
    );
    sandbox.metabrowser.takeAuthorTitles(linkEl, "How to start");
    assert.equal(linkEl.getAttribute("title"), null);

    // First hover triggers load, which fails offline and restores author title.
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: linkEl });
    await settle();
    assert.equal(loadAttempts, 1);
    assert.equal(linkEl.getAttribute("title"), "How to start");

    // Hover within 30s cooldown does NOT retry.
    now = 5_000;
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: linkEl });
    await settle();
    assert.equal(loadAttempts, 1, "loadLinkCards did not spam inside cooldown");

    // A11: Links rendered DURING the 30s cooldown are still queued in `pendingRoots`
    // (returning `false` so their native author titles stay intact during the outage)
    // and recover cleanly once cooldown expires or `"online"` fires.
    const lateLinkEl = new MiniEl("a", {
      href: "/view/docs/late.md",
      title: "Late guide",
    });
    lateLinkEl.append("Late");
    rootEl.append(lateLinkEl);
    const lateTarget = {
      kind: "view",
      target: { path: "docs/late.md" },
      localization: "revision",
    };
    assert.equal(
      sandbox.metabrowser.previewLink(rootEl, lateLinkEl, lateTarget, {
        authorTitle: "Late guide",
      }),
      false,
      "previewLink during cooldown returns false so caller preserves native title",
    );
    assert.equal(
      lateLinkEl.getAttribute("title"),
      "Late guide",
      "late link kept native author title intact during cooldown",
    );
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: lateLinkEl });
    await settle();
    assert.equal(loadAttempts, 1, "hovering late link during cooldown did not spam");

    // Recovery: either advance past 30s cooldown or fire `"online"`.
    shouldFail = false;
    if (triggerOnline) {
      now = 6_000;
      for (const fn of windowListeners.get("online") ?? []) {
        fn({ type: "online" });
      }
    } else {
      now = 31_000;
    }
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: lateLinkEl });
    await settle();
    assert.equal(loadAttempts, 2, "loadLinkCards retried after recovery");
    assert.equal(
      registeredInBundle.length,
      2,
      "both pre-outage and mid-cooldown links handed over cleanly",
    );
    assert.equal(linkEl.getAttribute("title"), null, "author title re-taken after recovery");
    assert.equal(
      lateLinkEl.getAttribute("title"),
      null,
      "mid-cooldown link author title taken cleanly upon handover",
    );
    return loadAttempts;
  }

  const linkCardsCooldownAttempts = await runLinkCardsRecovery(false);
  const linkCardsOnlineAttempts = await runLinkCardsRecovery(true);

  // Part B: `loadStateGlyphs` in `static/link-previews.js`
  async function runStateGlyphsRecovery(triggerOnline) {
    let now = 0;
    let nextTimer = 1;
    const timers = new Map();
    const windowListeners = new Map();
    let pluginLoadAttempts = 0;
    let pluginShouldFail = true;
    const shownCards = [];

    class CardEl {
      constructor(tag) {
        this.nodeType = 1;
        this.tagName = tag.toUpperCase();
        this.parentNode = null;
        this.childNodes = [];
        this.attributes = new Map();
        this.listeners = new Map();
        this.isDocument = false;
      }
      append(...nodes) {
        for (const node of nodes) {
          if (typeof node === "string") {
            this.childNodes.push({
              nodeType: 3,
              nodeValue: node,
              textContent: node,
              parentNode: this,
            });
          } else {
            node.parentNode = this;
            this.childNodes.push(node);
          }
        }
      }
      get textContent() {
        return this.childNodes.map((child) => child.textContent ?? "").join("");
      }
      get lastElementChild() {
        return this.childNodes.findLast((node) => node.nodeType === 1) ?? null;
      }
      getAttribute(name) {
        return this.attributes.get(name) ?? null;
      }
      setAttribute(name, value) {
        this.attributes.set(name, String(value));
      }
      hasAttribute(name) {
        return this.attributes.has(name);
      }
      removeAttribute(name) {
        this.attributes.delete(name);
      }
      querySelectorAll() {
        return [];
      }
      contains(other) {
        for (let at = other; at; at = at.parentNode) {
          if (at === this) {
            return true;
          }
        }
        return false;
      }
      get isConnected() {
        for (let at = this; at; at = at.parentNode) {
          if (at.isDocument) {
            return true;
          }
        }
        return false;
      }
      addEventListener(type, fn) {
        this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
      }
      removeEventListener(type, fn) {
        this.listeners.set(
          type,
          (this.listeners.get(type) ?? []).filter((each) => each !== fn),
        );
      }
      dispatch(type, event) {
        for (const fn of [...(this.listeners.get(type) ?? [])]) {
          fn(event);
        }
      }
    }

    const doc = new CardEl("document");
    doc.isDocument = true;
    doc.baseURI = "http://127.0.0.1:8000/view/README.md";
    doc.createElement = (tag) => new CardEl(tag);
    const mb = {
      repository: { owner: "octo", name: "demo" },
      decorateExternalLink(anchor, opts = {}) {
        const span = new CardEl("span");
        span.innerHTML = opts.icon?.outerHTML ?? "<svg data-neutral-pr></svg>";
        anchor.append(span);
        return anchor;
      },
      tooltip: {
        show(html) {
          shownCards.push(html);
        },
        hide() {},
      },
      plugins: {
        async load(name) {
          assert.equal(name, "github");
          pluginLoadAttempts += 1;
          if (pluginShouldFail) {
            throw new Error("transient plugin error");
          }
          return {
            pullStateIcon: (state) => ({ outerHTML: `<svg data-state-glyph="${state}"></svg>` }),
          };
        },
      },
    };
    const ctx = {
      URL,
      URLSearchParams,
      Map,
      Set,
      WeakMap,
      performance: { now: () => now },
      console: { warn() {} },
      document: doc,
      metabrowser: mb,
      setTimeout(cb, delay = 0) {
        const id = nextTimer++;
        timers.set(id, { at: now + Math.max(0, delay), cb });
        return id;
      },
      clearTimeout: (id) => timers.delete(id),
      addEventListener(type, fn) {
        windowListeners.set(type, [...(windowListeners.get(type) ?? []), fn]);
      },
      removeEventListener() {},
      MetabrowserOutsideLinks: {
        address: () => null,
        label: String,
        glyph: () => "<svg/>",
      },
    };
    ctx.window = ctx;
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(staticRoot, "formatters.js"), "utf8"), ctx, {
      filename: "formatters.js",
    });
    vm.runInContext(fs.readFileSync(path.join(staticRoot, "link-previews.js"), "utf8"), ctx, {
      filename: "link-previews.js",
    });

    const flushTimers = async (to) => {
      await settle();
      for (;;) {
        const due = [...timers.entries()]
          .filter(([, timer]) => timer.at <= to)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) {
          break;
        }
        timers.delete(due[0]);
        now = due[1].at;
        due[1].cb();
        await settle();
      }
      now = Math.max(now, to);
    };

    ctx.MetabrowserLinkPreviews.provide("pull", {
      known: () => null,
      summary: async (target) => ({ title: `Change ${target.number}`, state: "open" }),
    });

    const rootEl = new CardEl("div");
    doc.append(rootEl);
    const linkA = new CardEl("a");
    linkA.setAttribute("href", "/pull/12");
    linkA.append("#12");
    const linkB = new CardEl("a");
    linkB.setAttribute("href", "/pull/13");
    linkB.append("#13");
    rootEl.append(linkA, linkB);

    assert.equal(
      ctx.MetabrowserLinkPreviews.register(
        rootEl,
        linkA,
        {
          kind: "route",
          localization: "pull",
          href: "/pull/12",
          pull: { number: 12, tab: "", file: "" },
        },
        mb,
        {},
      ),
      true,
    );
    assert.equal(
      ctx.MetabrowserLinkPreviews.register(
        rootEl,
        linkB,
        {
          kind: "route",
          localization: "pull",
          href: "/pull/13",
          pull: { number: 13, tab: "", file: "" },
        },
        mb,
        {},
      ),
      true,
    );

    // First rest triggers `loadStateGlyphs`, which fails.
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: linkA });
    await flushTimers(300);
    assert.equal(pluginLoadAttempts, 1);

    // Second rest inside 30s cooldown does NOT retry `plugins.load`.
    rootEl.dispatch("pointerout", { pointerType: "mouse", target: linkA, relatedTarget: rootEl });
    now = 5_000;
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: linkB });
    await flushTimers(5_300);
    assert.equal(pluginLoadAttempts, 1, "loadStateGlyphs stayed in cooldown");

    // Recovery after cooldown or `"online"` event.
    rootEl.dispatch("pointerout", { pointerType: "mouse", target: linkB, relatedTarget: rootEl });
    pluginShouldFail = false;
    if (triggerOnline) {
      now = 6_000;
      for (const fn of windowListeners.get("online") ?? []) {
        fn({ type: "online" });
      }
    } else {
      now = 36_000;
    }
    rootEl.dispatch("pointerover", { pointerType: "mouse", target: linkA });
    await flushTimers(now + 300);
    assert.equal(pluginLoadAttempts, 2, "loadStateGlyphs retried after recovery");
    assert.ok(
      shownCards.some((html) => html.includes('data-state-glyph="open"')),
      "recovered state glyph rendered on card",
    );
    return pluginLoadAttempts;
  }

  const stateGlyphsCooldownAttempts = await runStateGlyphsRecovery(false);
  const stateGlyphsOnlineAttempts = await runStateGlyphsRecovery(true);

  return {
    linkCardsCooldownAttempts,
    linkCardsOnlineAttempts,
    stateGlyphsCooldownAttempts,
    stateGlyphsOnlineAttempts,
  };
}

/**
 * Scenario 6: `static/plugin-sdk-views.js` `actorIdentity` offline / `BLOCK_REMOTE_IMAGES`
 * / error `personGlyph()` fallback.
 */
function testOfflineAvatars() {
  const avatar = "https://avatars.githubusercontent.com/u/12345?s=40";
  const createdImages = [];
  const doc = {
    createElement(tag) {
      const node = new Element(tag);
      if (tag === "img") {
        createdImages.push(node);
      }
      return node;
    },
  };
  const sandbox = createSdkSandbox({
    document: doc,
    navigator: { onLine: false },
    METABROWSER_SETTINGS: { BLOCK_REMOTE_IMAGES: false },
  });

  // Offline: placeholder true AND placeholder false with valid avatar both render personGlyph
  // immediately with zero `<img>` elements created.
  const offlineDefault = sandbox.metabrowser.actorIdentity("octo", { avatar });
  const offlineDenseRow = sandbox.metabrowser.actorIdentity("octo", {
    avatar,
    placeholder: false,
  });
  const offlineHtml = sandbox.metabrowser.actorIdentityHtml("octo", { avatar });
  assert.equal(createdImages.length, 0, "offline emitted zero external avatar <img> nodes");
  assert.match(offlineDefault.children[0].innerHTML, PERSON_GLYPH_PATTERN);
  assert.match(offlineDenseRow.children[0].innerHTML, PERSON_GLYPH_PATTERN);
  assert.equal(offlineHtml.includes("<img"), false, "actorIdentityHtml offline emits zero <img>");
  assert.ok(offlineHtml.includes("M17.925 20.056"), "actorIdentityHtml offline uses personGlyph");

  // Avatarless dense row still renders no box.
  const avatarlessDense = sandbox.metabrowser.actorIdentity("ghost", {
    avatar: null,
    placeholder: false,
  });
  assert.equal(avatarlessDense.children.length, 1);

  // Online with BLOCK_REMOTE_IMAGES=true: also emits zero `<img>` nodes (DOM and HTML forms).
  sandbox.navigator.onLine = true;
  sandbox.METABROWSER_SETTINGS.BLOCK_REMOTE_IMAGES = true;
  const blocked = sandbox.metabrowser.actorIdentity("octo", { avatar });
  const blockedHtml = sandbox.metabrowser.actorIdentityHtml("octo", { avatar });
  assert.equal(createdImages.length, 0, "BLOCK_REMOTE_IMAGES emitted zero avatar <img> nodes");
  assert.match(blocked.children[0].innerHTML, PERSON_GLYPH_PATTERN);
  assert.equal(
    blockedHtml.includes("<img"),
    false,
    "actorIdentityHtml under BLOCK_REMOTE_IMAGES emits zero <img>",
  );
  assert.ok(
    blockedHtml.includes("M17.925 20.056"),
    "actorIdentityHtml under BLOCK_REMOTE_IMAGES uses personGlyph",
  );

  // Online with remote images allowed: emits `<img>`, and `"error"` swaps cleanly to personGlyph.
  sandbox.METABROWSER_SETTINGS.BLOCK_REMOTE_IMAGES = false;
  const online = sandbox.metabrowser.actorIdentity("octo", { avatar });
  const onlineHtml = sandbox.metabrowser.actorIdentityHtml("octo", { avatar });
  assert.equal(createdImages.length, 1);
  const img = createdImages[0];
  assert.equal(img.getAttribute("src"), avatar);
  assert.ok(
    onlineHtml.includes(`<img class="actor-avatar-image"`) && onlineHtml.includes(avatar),
    "actorIdentityHtml online emits avatar <img>",
  );
  const box = online.children[0];
  img.events.get("error")();
  assert.equal(box.children.length, 0);
  assert.match(box.innerHTML, PERSON_GLYPH_PATTERN);

  return {
    offlineImagesCreated: 0,
    offlineHtmlBlocked: true,
    onlineErrorSwappedToGlyph: true,
  };
}

/**
 * Scenario 7: `static/inert-html.js` offline remote-image fallback & broken `<img>`
 * `error` replacement.
 */
function testInertImageFallbacks() {
  const inertPath = path.join(staticRoot, "inert-html.js");
  const context = { window: { navigator: { onLine: false } }, URL };
  vm.runInNewContext(fs.readFileSync(inertPath, "utf8"), context, { filename: inertPath });
  const inert = context.window.MetabrowserInertHtml;

  const makeEl = (tag, ownerDocument) => {
    const node = new Element(tag);
    node.nodeType = 1;
    node.tagName = tag.toUpperCase();
    node.ownerDocument = ownerDocument;
    node.closest = function (selector) {
      for (let at = this.parentNode; at; at = at.parentNode) {
        if (at.tag === selector) {
          return at;
        }
      }
      return null;
    };
    return node;
  };
  const doc = {
    createTextNode: (text) => String(text),
    createElement(tag) {
      return makeEl(tag, doc);
    },
  };
  const templateNode = (tag, attrs, children = []) => ({
    nodeType: 1,
    tagName: tag.toUpperCase(),
    getAttribute: (name) => attrs.find(([k]) => k === name)?.[1] ?? null,
    childNodes: children,
  });

  const remoteStandalone = templateNode("img", [
    ["src", "https://example.com/photo.png"],
    ["alt", "Architecture"],
  ]);
  const remoteInLink = templateNode(
    "a",
    [["href", "https://example.com/docs"]],
    [
      templateNode("img", [
        ["src", "https://example.com/badge.svg"],
        ["alt", "Build"],
      ]),
    ],
  );
  const localImage = templateNode("img", [
    ["src", "docs/diagram.png"],
    ["alt", "Local diagram"],
  ]);

  // Offline: remote images become accessible `.mb-image-fallback` chips without `<img>`;
  // local served images remain `<img>`.
  assert.equal(inert.blocksRemoteImages(), true);
  const offlineNodes = inert.sanitizeNodes([remoteStandalone, remoteInLink, localImage], doc, null);
  assert.equal(offlineNodes[0].tag, "a", "standalone offline remote image wrapped in link");
  assert.equal(offlineNodes[0].children[0].getAttribute("class"), "mb-image-fallback");
  assert.equal(offlineNodes[0].children[0].textContent, "Architecture");
  assert.equal(offlineNodes[1].tag, "a", "linked offline remote image keeps outer link");
  assert.equal(offlineNodes[1].children[0].tag, "span");
  assert.equal(offlineNodes[1].children[0].getAttribute("class"), "mb-image-fallback");
  assert.equal(offlineNodes[2].tag, "img", "local served image still kept offline");

  // Online: kept images attach an `error` listener that swaps broken images to `imageFallback`.
  context.window.navigator.onLine = true;
  assert.equal(inert.blocksRemoteImages(), false);
  const host = doc.createElement("div");
  const onlineNodes = inert.sanitizeNodes([remoteStandalone, remoteInLink, localImage], doc, null);
  host.append(...onlineNodes);
  assert.equal(host.children[0].tag, "img");
  assert.equal(host.children[1].children[0].tag, "img");
  assert.equal(host.children[2].tag, "img");

  // Trigger broken load on all three.
  host.children[0].events.get("error")();
  host.children[1].children[0].events.get("error")();
  host.children[2].events.get("error")();

  assert.equal(host.children[0].tag, "a", "broken standalone remote image swapped to linked chip");
  assert.equal(host.children[0].children[0].getAttribute("class"), "mb-image-fallback");
  assert.equal(host.children[0].children[0].textContent, "Architecture");
  assert.equal(host.children[1].tag, "a", "broken linked remote image kept outer link only");
  assert.equal(host.children[1].children[0].tag, "span");
  assert.equal(host.children[1].children[0].getAttribute("class"), "mb-image-fallback");
  assert.equal(
    host.children[2].tag,
    "span",
    "broken local image swapped to plain chip with no bogus external link",
  );
  assert.equal(host.children[2].getAttribute("class"), "mb-image-fallback");
  assert.equal(host.children[2].textContent, "Local diagram");

  return { offlineRemoteFallbacks: 2, onlineBrokenSwaps: 3 };
}

/**
 * Scenario 8: `stack-page.js` comparison, Docs, and rendered Markdown client keeps.
 */
async function testStackPageKeeps() {
  const recorded = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-stack-responses.json"), "utf8"),
  );
  const routeContext = { atob, btoa, TextDecoder, TextEncoder, Uint8Array };
  routeContext.window = routeContext;
  for (const name of ["navigation.js", "git-path.js"]) {
    const file = path.join(staticRoot, name);
    vm.runInNewContext(fs.readFileSync(file, "utf8"), routeContext, { filename: file });
  }

  const prevWindow = globalThis.window;
  const prevDocument = globalThis.document;
  const prevFetch = globalThis.fetch;
  const prevNode = globalThis.Node;
  const prevHTMLElement = globalThis.HTMLElement;
  const prevDOMParser = globalThis.DOMParser;
  const prevResizeObserver = globalThis.ResizeObserver;

  const timers = new Map();
  const idleCallbacks = [];
  const prefetchCalls = [];
  const markdownPrefetchCalls = [];
  let typeCountsCalls = 0;
  let failTypeCounts = true;
  let failPrefetch = false;

  const stackEnvelope = structuredClone(recorded.current);
  stackEnvelope.guide = null;
  stackEnvelope.probe = null;
  stackEnvelope.comparison = {
    ...stackEnvelope.comparison,
    rendered_route: "/api/plugin/github/pull-rendered-diff?stack=70&key=k1",
  };

  globalThis.Node = Element;
  globalThis.HTMLElement = Element;
  globalThis.document = {
    visibilityState: "visible",
    addEventListener() {},
    removeEventListener() {},
    createElement: (tag) => new Element(tag),
    importNode: () => new Element("svg"),
  };
  globalThis.window = {
    metabrowser: require("./changed-files-tree-fixture.js").liveUpdateSdk(),
    MetabrowserGitPath: routeContext.MetabrowserGitPath,
    MetabrowserNavigationRoute: routeContext.MetabrowserNavigationRoute,
    navigator: { onLine: true },
    location: { pathname: "/stack/70" },
    addEventListener() {},
    setTimeout(cb, delay) {
      const id = Symbol();
      timers.set(id, { cb, delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
  };
  globalThis.DOMParser = class {
    parseFromString() {
      return { body: { firstElementChild: null } };
    }
  };
  globalThis.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  globalThis.fetch = async (route) => {
    if (String(route).startsWith("/api/plugin/github/stack?")) {
      return {
        ok: true,
        status: 200,
        headers: { get: (n) => (n === "etag" ? '"stack-70"' : null) },
        json: async () => stackEnvelope,
      };
    }
    if (String(route).startsWith("/api/plugin/github/stacks")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"stacks-1"' },
        json: async () => ({
          state: "current",
          reason: null,
          source: stackEnvelope.source,
          reader: stackEnvelope.reader,
          fetched_at: stackEnvelope.fetched_at,
          fresh_for_s: 90,
          refreshing: false,
          last_refresh: null,
          complete: true,
          stacks: [],
        }),
      };
    }
    return { ok: false, status: 404, headers: { get: () => null }, json: async () => ({}) };
  };

  try {
    const compPrefetch = await import(
      pathToFileURL(path.join(githubRoot, "comparison-prefetch.js")).href
    ).then(withOperationalRequests);
    const stackMod = await import(pathToFileURL(path.join(githubRoot, "stack-page.js")).href).then(
      withOperationalRequests,
    );
    compPrefetch.documentComparisons.clear();

    const filesView = {
      async typeCounts() {
        typeCountsCalls += 1;
        if (failTypeCounts) {
          throw new Error("temporary typeCounts outage");
        }
        return { type_presets: [["docs", 1]], truncated: false };
      },
      async prefetch(target) {
        if (failPrefetch) {
          throw new Error("offline prefetch refusal");
        }
        prefetchCalls.push(target.group ?? "whole");
        return {
          manifest: {
            totals: { files: 2 },
            files: [
              {
                id: "f1",
                status: "modified",
                old: { path: "docs/plan.md" },
                new: { path: "docs/plan.md" },
              },
            ],
          },
        };
      },
      async prefetchMarkdown(_target, _raw, _signal, opens) {
        markdownPrefetchCalls.push(opens);
      },
      async summary() {
        return { dispose() {} };
      },
      async render(_host, ctx) {
        assert.ok(ctx.raw !== undefined, "render received kept raw comparison");
        return { dispose() {} };
      },
    };

    const mb = {
      ...require("./sdk-ref-fixture.js").refHelpers(document),
      ...require("./sdk-ref-fixture.js").agesFrom(document, () => ({
        label: "now",
        className: "age",
      })),
      formatTimestamp: () => "now",
      ensureAsset: async () => {},
      ensureKindAssets: async () => {},
      getRegisteredView: () => filesView,
      whenIdle(cb) {
        const entry = { cb, cancelled: false };
        idleCallbacks.push(entry);
        return () => {
          entry.cancelled = true;
        };
      },
      ...linkCardRegistration(),
    };

    // First mount: `typeCounts` fails transiently, should NOT permanently latch `docsFor`.
    const container1 = new Element("main");
    const first = stackMod.mountStackPage(
      container1,
      { number: 70, tab: "changes", open: async () => {} },
      mb,
    );
    await settle();
    assert.equal(typeCountsCalls, 1);
    assert.deepEqual(prefetchCalls, ["whole"], "whole stack comparison fetched once");
    first.dispose();

    // Second mount (simulating revisit): `typeCounts` succeeds, whole comparison hits
    // `documentComparisons` (zero extra whole prefetch!), Docs comparison warms on idle,
    // and rendered Markdown prefetches for Docs (`prefer-full`).
    failTypeCounts = false;
    const container2 = new Element("main");
    const second = stackMod.mountStackPage(
      container2,
      { number: 70, tab: "changes", open: async () => {} },
      mb,
    );
    await settle();
    for (const entry of idleCallbacks.splice(0)) {
      if (!entry.cancelled) {
        entry.cb();
      }
    }
    await settle();
    for (const entry of idleCallbacks.splice(0)) {
      if (!entry.cancelled) {
        entry.cb();
      }
    }
    await settle();
    assert.equal(typeCountsCalls, 2, "docsFor retried after earlier failure");
    assert.deepEqual(
      prefetchCalls,
      ["whole", "type:docs"],
      "revisit hit kept whole comparison and warmed Docs comparison once",
    );
    assert.ok(
      markdownPrefetchCalls.includes("prefer-full"),
      "Docs rendered Markdown prefetched on idle",
    );

    // Switching to Docs while offline (refusing any new prefetch) succeeds from keep!
    failPrefetch = true;
    second.setTab("docs");
    await settle();
    assert.deepEqual(prefetchCalls, ["whole", "type:docs"], "Docs tab drawn from keep offline");
    second.dispose();

    // Drain comparison-prefetch.js's deferred `later` (`setTimeout(cb, 0)`) measurement
    // macrotask so both kept comparisons are committed before snapshotting.
    for (
      let attempt = 0;
      attempt < 20 && compPrefetch.documentComparisons.snapshot().pending.length > 0;
      attempt += 1
    ) {
      await new Promise((resolve) => setTimeout(resolve, 10));
    }

    return {
      prefetchCalls,
      markdownPrefetchCalls,
      keptKeys: compPrefetch.documentComparisons.snapshot().kept.length,
    };
  } finally {
    globalThis.window = prevWindow;
    globalThis.document = prevDocument;
    globalThis.fetch = prevFetch;
    globalThis.Node = prevNode;
    globalThis.HTMLElement = prevHTMLElement;
    globalThis.DOMParser = prevDOMParser;
    globalThis.ResizeObserver = prevResizeObserver;
  }
}

/**
 * Scenario 9: `pull-size` client keep (`comparison-prefetch.js`) and `pulls-panel.js`
 * scroll-storm hold protection during GitHub outages / rate limits.
 */
async function testPullSizeKeepAndScrollHold() {
  const compPrefetch = await import(
    pathToFileURL(path.join(githubRoot, "comparison-prefetch.js")).href
  ).then(withOperationalRequests);

  const sizeKeep = compPrefetch.createPullSizeKeep({ maxEntries: 2 });
  let sizeFetches = 0;
  let sizeStatus = "measured";
  const loader = compPrefetch.pullSizeLoader(async (route) => {
    sizeFetches += 1;
    if (sizeStatus === "error") {
      return { ok: false, json: async () => ({}) };
    }
    if (sizeStatus === "unavailable") {
      return { ok: true, json: async () => ({ size: { state: "unavailable" } }) };
    }
    return {
      ok: true,
      json: async () => ({
        route,
        size: { state: "measured", pushed_bytes: 1200, diff_bytes: 4800 },
      }),
    };
  });

  const routeA = "/api/plugin/github/pull-size?number=1&left=a&right=b";
  const routeB = "/api/plugin/github/pull-size?number=2&left=a&right=c";
  const routeC = "/api/plugin/github/pull-size?number=3&left=a&right=d";

  // Non-measured and error answers are never kept.
  sizeStatus = "unavailable";
  assert.equal(await sizeKeep.read(routeA, (sig) => loader(routeA, sig)), null);
  assert.equal(sizeKeep.has(routeA), false);

  sizeStatus = "error";
  assert.equal(await sizeKeep.read(routeA, (sig) => loader(routeA, sig)), null);
  assert.equal(sizeKeep.has(routeA), false);

  // Measured answers join concurrent callers and stay kept offline.
  sizeStatus = "measured";
  sizeFetches = 0;
  const [one, two] = await Promise.all([
    sizeKeep.read(routeA, (sig) => loader(routeA, sig)),
    sizeKeep.read(routeA, (sig) => loader(routeA, sig)),
  ]);
  assert.equal(sizeFetches, 1, "concurrent pull-size callers shared one fetch");
  assert.deepEqual(one, { pushed_bytes: 1200, diff_bytes: 4800 });
  assert.deepEqual(two, one);

  sizeStatus = "error";
  const cached = await sizeKeep.read(routeA, (sig) => loader(routeA, sig));
  assert.deepEqual(cached, one);
  assert.equal(sizeFetches, 1, "kept pull-size returned without refetching offline");

  // LRU bound evicts oldest.
  sizeStatus = "measured";
  await sizeKeep.read(routeB, (sig) => loader(routeB, sig));
  await sizeKeep.read(routeC, (sig) => loader(routeC, sig));
  assert.deepEqual(sizeKeep.snapshot().kept, [routeB, routeC]);

  // Warmer populates `sizeKeep` when a warmed comparison exposes `size_route`.
  const warmKeep = compPrefetch.createComparisonKeep({ later: (cb) => cb() });
  const warmSizeKeep = compPrefetch.createPullSizeKeep();
  const warmScheduled = [];
  let warmedSizeCalls = 0;
  const warmer = compPrefetch.createComparisonWarmer({
    keep: warmKeep,
    sizeKeep: warmSizeKeep,
    read: async () => ({
      comparison: { left: "a", right: "b", route: "/comp/1", size_route: routeA },
      freshForMs: 60_000,
    }),
    load: async () => ({ manifest: { totals: { files: 1 } } }),
    loadSize: async () => {
      warmedSizeCalls += 1;
      return { pushed_bytes: 512, diff_bytes: 2048 };
    },
    schedule: (cb) => {
      warmScheduled.push(cb);
      return warmScheduled.length;
    },
    cancel() {},
    isVisible: () => true,
    now: () => 1000,
  });
  warmer.want([1]);
  warmScheduled.shift()();
  await settle();
  assert.equal(warmedSizeCalls, 1, "warmer populated pull-size keep");
  assert.deepEqual(warmSizeKeep.held(routeA), { pushed_bytes: 512, diff_bytes: 2048 });
  warmer.dispose();

  // A3: `pull-page.js` reads and populates the shared `documentPullSizes` keep (so a size
  // warmed by `pulls-panel.js` renders on `mountPullPage` with ZERO fetches offline, and an
  // unwarmed size fetched by `mountPullPage` becomes visible in `documentPullSizes`).
  const prevDoc = globalThis.document;
  const prevWin = globalThis.window;
  const prevFetch = globalThis.fetch;
  const prevParser = globalThis.DOMParser;
  let pullPageWarmedFetches = 0;
  let pullPageUnwarmedFetches = 0;
  try {
    const pullPageMod = await import(
      pathToFileURL(path.join(githubRoot, "pull-page.js")).href
    ).then(withOperationalRequests);

    const makeSizeEnv = (sizeRoute, left, right) => {
      const env = structuredClone(recorded.current.body);
      env.comparison_route = `/api/plugin/github/pull-comparison?number=7&left=${left}&right=${right}`;
      env.size_route = sizeRoute;
      env.record.comparison = {
        base: left,
        head: right,
        base_sha: left,
        certain: true,
        fetched_at: env.fetched_at,
      };
      return env;
    };

    const leftWarmed = "1".repeat(40);
    const rightWarmed = "2".repeat(40);
    const warmedRoute = `/api/plugin/github/pull-size?number=7&left=${leftWarmed}&right=${rightWarmed}`;
    const leftCold = "3".repeat(40);
    const rightCold = "4".repeat(40);
    const coldRoute = `/api/plugin/github/pull-size?number=7&left=${leftCold}&right=${rightCold}`;

    compPrefetch.documentPullSizes.clear();
    compPrefetch.documentComparisons.clear();
    compPrefetch.documentPullSizes.put(warmedRoute, { pushed_bytes: 1234, diff_bytes: 5678 });

    const runPullPageMount = async (env, { allowSizeFetch }) => {
      const frames = [];
      const idles = [];
      const doc = {
        visibilityState: "visible",
        activeElement: null,
        addEventListener() {},
        removeEventListener() {},
        createElement: (tag) => new Element(tag),
        importNode: () => new Element("svg"),
      };
      globalThis.document = doc;
      globalThis.window = {
        location: { pathname: "/pull/7" },
        addEventListener() {},
        removeEventListener() {},
        setTimeout: () => 1,
        clearTimeout() {},
        requestAnimationFrame(cb) {
          frames.push(cb);
          return frames.length;
        },
        cancelAnimationFrame() {},
        MetabrowserInertHtml: {
          sanitizeHtml: (html) => html,
          kpressProse: (html) => {
            const p = doc.createElement("p");
            p.textContent = html;
            return p;
          },
        },
      };
      globalThis.DOMParser = class {
        parseFromString() {
          return { body: { firstElementChild: null } };
        }
      };
      globalThis.fetch = async (url) => {
        const str = String(url);
        if (str === warmedRoute) {
          pullPageWarmedFetches += 1;
          throw new TypeError("offline: warmed pull-size must not fetch");
        }
        if (str === coldRoute) {
          pullPageUnwarmedFetches += 1;
          if (!allowSizeFetch) {
            throw new TypeError("offline");
          }
          return {
            ok: true,
            status: 200,
            headers: { get: () => null },
            json: async () => ({
              size: { state: "measured", pushed_bytes: 2048, diff_bytes: 8192 },
            }),
          };
        }
        if (str.startsWith("/api/plugin/github/pull-markdown?")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => null },
            json: async () => ({ record_revision: env.record_revision, html: "body", assets: {} }),
          };
        }
        return {
          ok: false,
          status: 404,
          headers: { get: () => null },
          json: async () => ({}),
        };
      };
      const container = new Element("main");
      const mb = {
        perf: {
          measure: (_l, work) => work(),
          measureAsync: (_l, work) => work(),
        },
        whenIdle: (cb) => {
          idles.push(cb);
          return () => {};
        },
        ensureAsset: async () => {},
        ensureKindAssets: async () => {},
        loadChangedFilesTree: async () => {},
        loadKpressAssets: async () => {},
        getRegisteredView: (kind, name) =>
          kind === "diff" && name === "diff"
            ? {
                prefetch: async () => ({ manifest: { totals: { files: 3 } } }),
                summary: async () => ({ dispose() {} }),
              }
            : null,
        changeSizeLine: (counts) => ({
          text: `${counts.files} files · ${counts.pushedBytes ?? "?"}/${counts.diffBytes ?? "?"}`,
          counts,
        }),
        changeSizeLineNodes: (line) => {
          const span = doc.createElement("span");
          span.textContent = line.text;
          return [span];
        },
        ...refHelpers(doc),
        ...agesFrom(doc, () => ({ label: "1d ago", className: "age" })),
        formatTimestamp: () => "Sep 16, 2026",
        navigation: { href: () => "/view/" },
        sourceKind: () => "filesystem",
        icons: { toggle: "" },
      };
      const handle = pullPageMod.mountPullPage(
        container,
        { number: 7, tab: "", reader: { initial: { body: env }, fetchAfterMs: 0 } },
        mb,
      );
      await handle.ready;
      handle.activate();
      await settle();
      for (let round = 0; round < 5 && (frames.length > 0 || idles.length > 0); round += 1) {
        while (frames.length > 0) {
          frames.shift()();
          await settle();
        }
        while (idles.length > 0) {
          idles.shift()();
          await settle();
        }
      }
      const sizeRow = container.querySelector(".github-pull-size");
      const sizeKey = sizeRow?.dataset?.sizeKey ?? "";
      handle.dispose();
      return sizeKey;
    };

    const warmedKey = await runPullPageMount(makeSizeEnv(warmedRoute, leftWarmed, rightWarmed), {
      allowSizeFetch: false,
    });
    assert.equal(pullPageWarmedFetches, 0, "warmed pull-size rendered offline with zero fetches");
    assert.ok(
      warmedKey.includes("1234") && warmedKey.includes("5678"),
      `warmed size rendered in .github-pull-size (got ${warmedKey})`,
    );

    const coldKey = await runPullPageMount(makeSizeEnv(coldRoute, leftCold, rightCold), {
      allowSizeFetch: true,
    });
    assert.equal(pullPageUnwarmedFetches, 1, "unwarmed pull-size fetched once");
    assert.ok(
      coldKey.includes("2048") && coldKey.includes("8192"),
      `fetched size rendered in .github-pull-size (got ${coldKey})`,
    );
    assert.deepEqual(
      compPrefetch.documentPullSizes.held(coldRoute),
      { pushed_bytes: 2048, diff_bytes: 8192 },
      "pull-page populated shared documentPullSizes keep",
    );
  } finally {
    globalThis.document = prevDoc;
    globalThis.window = prevWin;
    globalThis.fetch = prevFetch;
    globalThis.DOMParser = prevParser;
  }

  // `pulls-panel.js`: scrolling (`prepareVisible`) respects outage / rate-limit holds.
  const panelMod = await import(pathToFileURL(path.join(githubRoot, "pulls-panel.js")).href).then(
    withOperationalRequests,
  );
  const pullsFixtures = JSON.parse(
    fs.readFileSync(
      path.join(repoRoot, "tests/fixtures/github-pulls-panel-responses.json"),
      "utf8",
    ),
  );
  const listEnvelope = structuredClone(pullsFixtures.open_current.body);
  listEnvelope.generation = "gen-1:1";
  listEnvelope.rows = Array.from({ length: 16 }, (_, idx) => ({
    ...listEnvelope.rows[0],
    number: 100 + idx,
    title: `Change ${100 + idx}`,
    href: `/pull/${100 + idx}`,
  }));

  let now = Date.parse(listEnvelope.fetched_at);
  let corePrepares = 0;
  let holdNextPrepare = true;
  const timers = new Map();
  let timerSeq = 1;
  const controller = panelMod.createPullsController(
    {
      request: async (method, route) => {
        if (method === "POST" && route.startsWith("/api/plugin/github/pull-cores-prepare")) {
          corePrepares += 1;
          if (holdNextPrepare) {
            return {
              status: 200,
              etag: null,
              body: {
                preparation: "held",
                failure: {
                  outcome: "github_unavailable",
                  reset_at: new Date(now + 60_000).toISOString(),
                },
              },
            };
          }
          return {
            status: 200,
            etag: null,
            body: { preparation: "admitted", ready_numbers: [], retry_numbers: [] },
          };
        }
        if (method === "GET" && route.startsWith("/api/plugin/github/pulls?")) {
          return { status: 200, etag: '"pulls-1"', body: listEnvelope };
        }
        return { status: 200, etag: null, body: {} };
      },
      schedule: (cb, delay) => {
        const id = timerSeq++;
        timers.set(id, { at: now + delay, cb });
        return id;
      },
      cancel: (id) => timers.delete(id),
      now: () => now,
      isVisible: () => true,
      isOnline: () => true,
      formatCount: String,
      render() {},
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      markOutside() {},
      focusPlace: () => "list",
      open() {},
      filterChanged() {},
    },
    { filter: "open" },
  );

  await controller.start({ shown: true });
  await settle();
  // First viewport triggers a core prepare which receives a 60s `github_unavailable` hold.
  controller.prepareVisible([100, 101, 102, 103]);
  await settle();
  assert.equal(corePrepares, 1);

  // Scrolling through new rows during the hold MUST NOT reset `warmPaused` or storm the server.
  now += 5_000;
  controller.prepareVisible([104, 105, 106, 107]);
  await settle();
  now += 5_000;
  controller.prepareVisible([108, 109, 110, 111]);
  await settle();
  assert.equal(corePrepares, 1, "scrolling during outage hold caused zero extra core prepares");

  // Once reconnected / hold lifted, the latest viewport prepares cleanly.
  holdNextPrepare = false;
  controller.onOnline();
  await settle();
  controller.prepareVisible([108, 109, 110, 111]);
  await settle();
  assert.ok(corePrepares >= 2, "core prepare resumed after hold cleared");
  controller.dispose();

  return {
    sizeFetches,
    warmedSizeCalls,
    pullPageWarmedFetches,
    pullPageUnwarmedFetches,
    corePreparesDuringHold: 1,
    corePreparesAfterRecovery: corePrepares,
  };
}

/**
 * Scenario 10: `guided-review.js` transient failure Retry notice (zero inline Details)
 * and `print-ready.js` offline remote-image skipping.
 */
async function testGuidedReviewRetryAndOfflinePrint() {
  // Part A: `guided-review.js`
  const prevDocument = globalThis.document;
  const prevWindow = globalThis.window;
  const prevFetch = globalThis.fetch;

  const doc = {
    visibilityState: "visible",
    addEventListener() {},
    removeEventListener() {},
    createElement: (tag) => new Element(tag),
    createTextNode: (text) => String(text),
    importNode: () => new Element("svg"),
  };
  const sdk = require("./sdk-ref-fixture.js").refHelpers(doc);
  globalThis.document = doc;
  globalThis.window = { metabrowser: { renderInlineNotice: sdk.renderInlineNotice } };

  const rev = "a".repeat(64);
  let failStep1 = true;
  let failStep2 = true;
  let fetchCalls = 0;

  const stepPayload = (num) => ({
    state: "ready",
    record_revision: rev,
    comparison: { merge_base: "b".repeat(40), head: "c".repeat(40) },
    step_count: 2,
    titles: ["Overview step", "Second step"],
    outline: [
      { kind: "step", step: 1, title: "Overview step" },
      { kind: "step", step: 2, title: "Second step" },
    ],
    step: num,
    group: null,
    title: num === 1 ? "Overview step" : "Second step",
    note: "Plain note.",
    note_html: null,
    group_note_html: null,
    references: [],
  });

  globalThis.fetch = async (url) => {
    fetchCalls += 1;
    const stepParam = Number(new URL(String(url), "http://localhost").searchParams.get("step"));
    if (stepParam === 1 && failStep1) {
      return { ok: false, status: 503, text: async () => "{}" };
    }
    if (stepParam === 2 && failStep2) {
      throw new TypeError("offline");
    }
    return { ok: true, status: 200, text: async () => JSON.stringify(stepPayload(stepParam)) };
  };

  let guidedSummary;
  try {
    const readsMod = await import(pathToFileURL(path.join(githubRoot, "guide-reads.js")).href);
    const guideMod = await import(pathToFileURL(path.join(githubRoot, "guided-review.js")).href);
    readsMod.guideReads.clear();

    const host = new Element("section");
    const view = guideMod.mountGuidedReview(
      host,
      null,
      { kind: "pull", number: 7 },
      {
        open() {},
        openPull() {},
        age: () => new Element("span"),
        shortCommit: (sha) => sha.slice(0, 7),
        identity: (login) => Object.assign(new Element("span"), { textContent: login }),
        titleNodes: (title) => [title],
        stackGlyph: () => null,
        loadStyles: async () => {},
        loadDrawPatch: async () => () => ({ dispose() {} }),
        loadDrawDocument: async () => null,
        loadDrawProse: async () => null,
        refusalNote: () => null,
        renderInlineNotice: sdk.renderInlineNotice,
        ahead: () => () => {},
      },
    );

    // Transient initial failure -> calm inline notice with a single Retry button and ZERO Details.
    view.show(rev, false);
    await settle();
    const errorWrap = host.querySelector(".github-pull-guide-error");
    assert.ok(errorWrap && !errorWrap.hidden, "error notice shown on transient initial failure");
    assert.equal(errorWrap.querySelector(".notice")?.textContent, "Could not load the guide.");
    const buttons = [...errorWrap.descendants()].filter((node) => node.tag === "button");
    assert.deepEqual(
      buttons.map((b) => b.textContent),
      ["Retry"],
      "exactly one Retry button and no Details toggle",
    );
    assert.equal(host.querySelector("details"), null, "no <details> element in guided review");

    // Click Retry after reconnecting -> error notice clears and Step 1 loads cleanly.
    failStep1 = false;
    buttons[0].events.get("click")();
    await settle();
    assert.equal(errorWrap.hidden, true, "error notice cleared after retry succeeded");
    assert.equal(
      host.querySelectorAll(".github-pull-guide-steps-item").length,
      3,
      "outline lists Overview + 2 steps",
    );

    // Navigate to Step 2 while offline -> step error notice with Retry, outline preserved.
    view.go(2);
    await settle();
    assert.equal(errorWrap.hidden, false);
    assert.equal(errorWrap.querySelector(".notice")?.textContent, "Could not load this step.");
    const stepButtons = [...errorWrap.descendants()].filter((node) => node.tag === "button");
    assert.deepEqual(
      stepButtons.map((b) => b.textContent),
      ["Retry"],
    );

    // Click Retry on Step 2 -> loads Step 2 cleanly.
    failStep2 = false;
    stepButtons[0].events.get("click")();
    await settle();
    assert.equal(errorWrap.hidden, true);
    assert.equal(host.querySelector(".github-pull-guide-title")?.textContent, "Second step");
    view.dispose();
    guidedSummary = { fetchCalls, retriedInitialAndStep: true };
  } finally {
    globalThis.document = prevDocument;
    globalThis.window = prevWindow;
    globalThis.fetch = prevFetch;
  }

  // Part B: `markdown/print-ready.js` `loadImagesForPrint`
  const printMod = await import(pathToFileURL(path.join(markdownRoot, "print-ready.js")).href);

  function fakeImage(
    src,
    { complete = false, loading = "lazy", pageOrigin = "http://127.0.0.1:8000" } = {},
  ) {
    const listeners = new Map();
    const attrs = new Map([
      ["src", src],
      ["loading", loading],
    ]);
    return {
      src,
      complete,
      ownerDocument: {
        baseURI: `${pageOrigin}/view/README.md`,
        defaultView: {
          location: { origin: pageOrigin },
        },
      },
      getAttribute: (name) => attrs.get(name) ?? null,
      setAttribute: (name, value) => attrs.set(name, String(value)),
      addEventListener(type, fn) {
        listeners.set(type, [...(listeners.get(type) ?? []), fn]);
      },
      removeEventListener(type, fn) {
        listeners.set(
          type,
          (listeners.get(type) ?? []).filter((each) => each !== fn),
        );
      },
      fire(type) {
        for (const fn of [...(listeners.get(type) ?? [])]) {
          fn();
        }
      },
    };
  }

  function makeRoot(images, onLine) {
    return {
      ownerDocument: {
        defaultView: { navigator: { onLine } },
      },
      querySelectorAll: (selector) => (selector === "img" ? images : []),
    };
  }

  // Offline: remote https:// and http:// images are skipped (never made eager, never waited),
  // while local relative and same-origin images ARE made eager and waited.
  const remoteHttps = fakeImage("https://cdn.example.com/banner.png");
  const remoteHttp = fakeImage("http://cdn.example.com/logo.png");
  const localRel = fakeImage("/raw?path=docs/diagram.png");
  const sameOrigin = fakeImage("http://127.0.0.1:8000/raw?path=docs/chart.png");
  const alreadyLoaded = fakeImage("https://cdn.example.com/cached.png", { complete: true });

  const offlineWait = printMod.loadImagesForPrint(
    makeRoot([remoteHttps, remoteHttp, localRel, sameOrigin, alreadyLoaded], false),
  );
  assert.equal(remoteHttps.getAttribute("loading"), "lazy", "remote https kept lazy offline");
  assert.equal(remoteHttp.getAttribute("loading"), "lazy", "remote http kept lazy offline");
  assert.equal(localRel.getAttribute("loading"), "eager", "local relative made eager offline");
  assert.equal(sameOrigin.getAttribute("loading"), "eager", "same-origin made eager offline");
  localRel.fire("load");
  sameOrigin.fire("load");
  const offlineWaited = await offlineWait;
  assert.equal(offlineWaited, 2, "offline waited only for the 2 local images");

  // Offline with ONLY uncached remote images resolves immediately with 0 waited.
  const onlyRemote = fakeImage("https://cdn.example.com/only.png");
  const zeroWaited = await printMod.loadImagesForPrint(makeRoot([onlyRemote], false));
  assert.equal(zeroWaited, 0);
  assert.equal(onlyRemote.getAttribute("loading"), "lazy");

  // Online: remote image IS made eager and waited.
  const onlineRemote = fakeImage("https://cdn.example.com/online.png");
  const onlineWait = printMod.loadImagesForPrint(makeRoot([onlineRemote], true));
  assert.equal(onlineRemote.getAttribute("loading"), "eager");
  onlineRemote.fire("load");
  assert.equal(await onlineWait, 1);

  return {
    guided: guidedSummary,
    print: { offlineWaited, zeroWaited, onlineWaited: 1 },
  };
}

async function main() {
  // Stub `diff-view.js` only when `diff/index.js` imports it in Scenario 1 (matching
  // `diff-comparison-route-behavior.js`).
  registerHooks({
    load(url, context, nextLoad) {
      if (url.endsWith("/builtin_plugins/diff/diff-view.js")) {
        return {
          format: "module",
          shortCircuit: true,
          source:
            "export const setChangeLoader = () => {}; export const setGapLoader = () => {}; export const mountDiffView = (_h, d, _a, o) => ({ document: d, options: o, dispose() {} }); export const mountDiffSummary = () => ({ dispose() {} }); export const fileDisclosure = () => {}; export const presentationControlHtml = () => ''; export const mountFilePatch = () => ({ dispose() {} });",
        };
      }
      return nextLoad(url, context);
    },
  });

  const report = {
    ok: true,
    scenarios: {
      diff_type_counts_and_rendered_prefetch: await testDiffTypeCountsAndRenderedPrefetch(),
      hover_prefetch_etag: await testHoverPrefetchSavesEtag(),
      link_cards_and_state_glyphs_cooldown: await testLinkCardsAndStateGlyphCooldownRetries(),
      offline_avatars: testOfflineAvatars(),
      inert_image_fallbacks: testInertImageFallbacks(),
      stack_page_keeps: await testStackPageKeeps(),
      pull_size_keep_and_scroll_hold: await testPullSizeKeepAndScrollHold(),
      guided_review_retry_and_offline_print: await testGuidedReviewRetryAndOfflinePrint(),
    },
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error?.stack ?? error);
  process.exit(1);
});
