const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const appSource = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/app.js"), "utf8");
const failures = [];

function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

function lift(pattern, name) {
  const match = appSource.match(pattern);
  if (!match) {
    throw new Error(`${name} not found in app.js`);
  }
  return match[0];
}

function liftFunction(name) {
  return lift(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`), name);
}

function liftAsyncFunction(name) {
  return lift(new RegExp(`async function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`), name);
}

async function flush() {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

(async () => {
  // 1. Test initNavScrollShadow steady-scroll short-circuit & forced tab-switch update.
  function makeChrome(name, hidden = false) {
    const classes = new Set();
    return {
      name,
      hidden,
      classList: {
        toggle(cls, force) {
          if (force) {
            classes.add(cls);
          } else {
            classes.delete(cls);
          }
        },
        contains: (cls) => classes.has(cls),
      },
    };
  }

  const filterBar = makeChrome("filter", false);
  const gitBar = makeChrome("git", true);
  const tabBar = makeChrome("tabs", false);
  let querySelectorCalls = 0;
  let querySelectorAllCalls = 0;
  let scrollListener = null;

  const pane = {
    querySelector(selector) {
      querySelectorCalls += 1;
      if (selector.includes("[data-nav-toolbar]:not([hidden])")) {
        return [filterBar, gitBar].find((el) => !el.hidden) ?? null;
      }
      return null;
    },
    querySelectorAll() {
      querySelectorAllCalls += 1;
      return [tabBar, filterBar, gitBar];
    },
  };
  const treeContent = {
    scrollTop: 0,
    parentElement: pane,
    addEventListener(event, fn, opts) {
      if (event === "scroll") {
        scrollListener = { fn, opts };
      }
    },
  };

  const navSandbox = {
    document: {
      getElementById(id) {
        if (id === "nav-filter-bar") {
          return filterBar;
        }
        if (id === "tree-content") {
          return treeContent;
        }
        return null;
      },
    },
    queryHtml: (sel) => (sel === ".nav-tab-bar" ? tabBar : null),
  };
  vm.createContext(navSandbox);
  vm.runInContext(
    [
      "var navScrollShadowUpdate = null;",
      liftFunction("initNavScrollShadow"),
      "initNavScrollShadow();",
    ].join("\n"),
    navSandbox,
    { filename: "nav-scroll-shadow.js" },
  );

  check("scroll listener is passive", scrollListener?.opts?.passive === true);
  check("initial shadow off at scrollTop=0", !filterBar.classList.contains("scrolled"));
  querySelectorCalls = 0;
  querySelectorAllCalls = 0;

  // Steady at scrollTop=0: zero DOM queries.
  scrollListener.fn();
  scrollListener.fn();
  check(
    "steady scrollTop=0 performs zero DOM queries",
    querySelectorCalls === 0 && querySelectorAllCalls === 0,
    JSON.stringify({ querySelectorCalls, querySelectorAllCalls }),
  );

  // Cross 0 -> 12: queries once and sets scrolled.
  treeContent.scrollTop = 12;
  scrollListener.fn();
  check(
    "crossing 0 -> 12 updates shadow with one query pair",
    filterBar.classList.contains("scrolled") &&
      !gitBar.classList.contains("scrolled") &&
      querySelectorCalls === 1 &&
      querySelectorAllCalls === 1,
    JSON.stringify({ querySelectorCalls, querySelectorAllCalls }),
  );

  // Steady scrolling while > 0: ZERO querySelector / querySelectorAll calls!
  querySelectorCalls = 0;
  querySelectorAllCalls = 0;
  for (const pos of [24, 60, 180, 420, 960, 1400]) {
    treeContent.scrollTop = pos;
    scrollListener.fn();
  }
  check(
    "steady scrolling (scrollTop > 0) performs zero DOM queries",
    querySelectorCalls === 0 && querySelectorAllCalls === 0,
    JSON.stringify({ querySelectorCalls, querySelectorAllCalls }),
  );

  // Forced update on tab switch (filterBar hidden, gitBar visible): moves shadow!
  filterBar.hidden = true;
  gitBar.hidden = false;
  navSandbox.navScrollShadowUpdate();
  check(
    "navScrollShadowUpdate forces full sync across tab switch",
    !filterBar.classList.contains("scrolled") &&
      gitBar.classList.contains("scrolled") &&
      querySelectorCalls === 1 &&
      querySelectorAllCalls === 1,
  );

  // Cross back to 0: clears shadow.
  querySelectorCalls = 0;
  querySelectorAllCalls = 0;
  treeContent.scrollTop = 0;
  scrollListener.fn();
  check(
    "crossing > 0 -> 0 clears shadow",
    !gitBar.classList.contains("scrolled") &&
      querySelectorCalls === 1 &&
      querySelectorAllCalls === 1,
  );

  // 2. Test hover prefetch warming Markdown renders.
  const fetchedUrls = [];
  const kindAssetCalls = [];
  const pluginLoadCalls = [];
  const prefetchRenderCalls = [];
  const apiResponses = new Map([
    [
      "docs/readme.md",
      { path: "docs/readme.md", kind: "markdown", content: "# Hi", mtime_hash: "m1" },
    ],
    ["src/main.py", { path: "src/main.py", kind: "text", content: "print(1)", mtime_hash: "m2" }],
  ]);

  const hoverSandbox = {
    AbortController,
    CACHE_MAX: 64,
    FILE_PREFETCH_MAX_CONCURRENT: 2,
    activeFiles: new Set(),
    currentPath: "",
    fileCache: new Map(),
    fileNeedsRevalidate: new Set(),
    hoverPrefetchTimer: null,
    hoverPrefetchPath: "",
    hoverPrefetchController: null,
    hoverPrefetchPromise: null,
    hoverPrefetchInFlight: 0,
    clearTimeout,
    setTimeout,
    evictFileCacheMetadata: () => {},
    cachePut: (map, key, val) => map.set(key, val),
    responsePerfMeta: () => ({}),
    _perf: { measureAsync: (_name, fn) => fn() },
    fetch: async (url) => {
      fetchedUrls.push(url);
      const parsed = new URL(url, "http://localhost");
      const p = parsed.searchParams.get("path");
      const body = apiResponses.get(p);
      return {
        ok: Boolean(body),
        json: async () => body,
      };
    },
    window: {
      metabrowser: {
        ensureKindAssets: async (kind) => {
          kindAssetCalls.push(kind);
        },
        plugins: {
          load: async (name) => {
            pluginLoadCalls.push(name);
            return {
              prefetchRender: async (ctx, opts) => {
                prefetchRenderCalls.push({ ctx, signal: opts.signal });
              },
            };
          },
        },
      },
    },
  };
  vm.createContext(hoverSandbox);
  vm.runInContext(
    [
      liftAsyncFunction("settleHoverPrefetchForSelection"),
      liftFunction("abortHoverPrefetch"),
      liftFunction("warmMarkdownHoverRender"),
      liftFunction("startHoverPrefetch"),
    ].join("\n"),
    hoverSandbox,
    { filename: "hover-render.js" },
  );

  // Keep prefetchRender pending so we exercise the real hover-to-click window:
  // /api/file has already resolved while GET /api/kpress/render is still in flight.
  const pendingPrefetches = [];
  hoverSandbox.window.metabrowser.plugins.load = async (name) => {
    pluginLoadCalls.push(name);
    return {
      prefetchRender: (ctx, opts) => {
        prefetchRenderCalls.push({ ctx, signal: opts.signal });
        return new Promise((resolve) => {
          pendingPrefetches.push(resolve);
        });
      },
    };
  };

  // Uncached markdown file: fetches /api/file, caches it, warms assets + prefetchRender.
  hoverSandbox.hoverPrefetchPath = "docs/readme.md";
  hoverSandbox.startHoverPrefetch("docs/readme.md");
  await flush();
  check("uncached markdown hover fetched /api/file", fetchedUrls.length === 1);
  check("uncached markdown hover cached file", hoverSandbox.fileCache.has("docs/readme.md"));
  check(
    "uncached markdown hover warmed markdown assets & prefetchRender",
    kindAssetCalls.length === 1 &&
      kindAssetCalls[0] === "markdown" &&
      pluginLoadCalls.length === 1 &&
      prefetchRenderCalls.length === 1 &&
      prefetchRenderCalls[0].ctx.path === "docs/readme.md",
    JSON.stringify({ kindAssetCalls, pluginLoadCalls, count: prefetchRenderCalls.length }),
  );
  check(
    "hoverPrefetchPath remains armed after /api/file while prefetchRender is in flight",
    hoverSandbox.hoverPrefetchPath === "docs/readme.md",
    JSON.stringify({ hoverPrefetchPath: hoverSandbox.hoverPrefetchPath }),
  );

  // Selecting the hovered file (WITHOUT manually resetting hoverPrefetchPath!) keeps its signal unaborted.
  const signalBeforeSelect = prefetchRenderCalls[0].signal;
  await hoverSandbox.settleHoverPrefetchForSelection("docs/readme.md");
  check(
    "selecting hovered file after /api/file settles does not abort its in-flight warm render",
    signalBeforeSelect.aborted === false,
  );
  pendingPrefetches.shift()?.();
  await flush();

  // Already-cached markdown file: skips /api/file and directly warms prefetchRender.
  hoverSandbox.startHoverPrefetch("docs/readme.md");
  await flush();
  check(
    "hot fileCache markdown hover skips /api/file and warms prefetchRender",
    fetchedUrls.length === 1 && prefetchRenderCalls.length === 2,
    JSON.stringify({ fetched: fetchedUrls.length, warmed: prefetchRenderCalls.length }),
  );

  // Aborting hover (mouseleave / clicking another file) aborts the warm render signal.
  const secondSignal = prefetchRenderCalls[1].signal;
  hoverSandbox.abortHoverPrefetch();
  check("abortHoverPrefetch aborts warm render signal", secondSignal.aborted === true);
  pendingPrefetches.shift()?.();
  await flush();

  // Clicking a hovered file while /api/file is in flight, then clicking a DIFFERENT file
  // before /api/file resolves, must abort the first fetch so no orphaned warm render runs.
  hoverSandbox.fileCache.delete("docs/readme.md");
  let resolveSlowFetch;
  const origFetch = hoverSandbox.fetch;
  hoverSandbox.fetch = (url, opts) =>
    new Promise((resolve) => {
      fetchedUrls.push(url);
      resolveSlowFetch = () =>
        resolve(
          opts?.signal?.aborted
            ? { ok: false, json: async () => null }
            : { ok: true, json: async () => apiResponses.get("docs/readme.md") },
        );
    });
  hoverSandbox.startHoverPrefetch("docs/readme.md");
  const settleFirst = hoverSandbox.settleHoverPrefetchForSelection("docs/readme.md");
  await hoverSandbox.settleHoverPrefetchForSelection("src/main.py");
  resolveSlowFetch();
  await settleFirst;
  await flush();
  check(
    "switching selection mid-/api/file aborts orphaned warm render",
    prefetchRenderCalls.length === 2,
    String(prefetchRenderCalls.length),
  );
  hoverSandbox.fetch = origFetch;
  hoverSandbox.fileCache.set("docs/readme.md", apiResponses.get("docs/readme.md"));

  // Cached markdown file needing revalidation is NOT warmed with stale envelope.
  hoverSandbox.fileNeedsRevalidate.add("docs/readme.md");
  hoverSandbox.startHoverPrefetch("docs/readme.md");
  await flush();
  check(
    "fileNeedsRevalidate skips warming with stale cached envelope",
    prefetchRenderCalls.length === 2,
  );
  hoverSandbox.fileNeedsRevalidate.delete("docs/readme.md");

  // Non-markdown file fetches /api/file but does NOT warm markdown assets/prefetchRender.
  hoverSandbox.hoverPrefetchPath = "src/main.py";
  hoverSandbox.startHoverPrefetch("src/main.py");
  await flush();
  check(
    "non-markdown hover fetches /api/file without loading markdown plugin",
    fetchedUrls.length === 3 && kindAssetCalls.length === 2 && prefetchRenderCalls.length === 2,
  );

  if (failures.length) {
    console.error(`hover render & nav shadow FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  console.log("hover render & nav shadow OK");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
