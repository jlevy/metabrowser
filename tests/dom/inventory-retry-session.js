// Browserless session: the retry an inventory route's 503 asks for.
//
// A route that reads the inventory answers 503 with a `code` that starts with
// `inventory_`, a sentence for the reader in `error`, and, when asking again can help,
// `Retry-After` (src/metabrowser/inventory_moved.py). The shell's and the SDK's inventory
// reads go through `fetchInventory` in plugin-sdk.js, which hands such an answer to
// static/inventory-retry.js, an on-demand bundle: it waits as long as the server
// says, no longer than its longest wait, asks again at most its number of attempts, and
// otherwise lets the last answer stand (docs/project/architecture/arch-browser-shell.md,
// "Inventory Retry").
//
// Each page here runs the production scripts: request-error.js, plugin-sdk.js and the
// modules it needs, and inventory-retry.js, loaded as the asset loader loads it, at the
// first 503. The Files tree's scenarios run app.js's loadTree and filesMetadataBand,
// extracted verbatim, as page-connections-session.js extracts the stream's wiring; the
// folder's scenario runs the SDK's watchRollup, which a folder view's totals use.
//
// Only the browser and the server are doubles. The server answers each request from the
// scenario's script and can hold an answer; the clock moves only when a step says so; the
// document holds the Files panel's metadata band and its tree. A step's `did` is what the
// page did, in order, and `after` is what it then shows: the band's status lines, its
// pending timers, and the tree panel's markup when a load wrote it.
//
// The double answers as the server does (`InventoryOutcome` in inventory_moved.py): each
// code's sentence is the server's, the body always carries `retry_after_s`, and
// `Retry-After` comes only with a hint. `inventory_unavailable` is a root left failed,
// whose hint is the time until the server probes it again, or an inventory that is closed
// or was never opened, which nothing reopens, so it has no hint. `answers` in the
// transcript is every inventory answer the double gave, and
// tests/test_inventory_retry_session.py ties each to the server's.
//
// The progress scenario runs app.js's progress poll, extracted verbatim, against the
// answer /api/index/progress gives a root left failed: a 200 whose status is `failed`
// (events_route.py, `_unserved_progress`), which is no 503 and ends the poll.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const appSource = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");

// What plugin-sdk.js needs loaded before it, as the shell's startup scripts order them.
const SDK_SCRIPTS = [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "contribution-registry.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "plugin-sdk.js",
];

// The server's sentence for each code (`_SUMMARIES` in inventory_moved.py).
const SENTENCES = {
  inventory_version_moved: "Inventory changed while this answer was read",
  inventory_provider_failed: "The inventory provider failed while this answer was read",
  inventory_unavailable: "The folder's inventory is unavailable",
};

// Each inventory answer the double gave, by its description: its `Retry-After` and body.
/** @type {Map<string, { "Retry-After": string | null, body: object }>} */
const served = new Map();

/**
 * The answer /api/index/progress gives a root left failed, as
 * tests/golden/cli-api-inventory-moved.txt pins the server's: read from there, so the
 * double cannot drift from it.
 */
function failedRootProgress() {
  const golden = fs.readFileSync(
    path.join(repoRoot, "tests/golden/cli-api-inventory-moved.txt"),
    "utf8",
  );
  const match = golden.match(
    /^# metab <ROOT>\/failedroot --api \/api\/index\/progress\nexit: 0\n--- stdout ---\napi: \/api\/index\/progress\nstatus: 200\n(\{[\s\S]*?^\})$/m,
  );
  if (!match) {
    throw new Error("cli-api-inventory-moved.txt pins no failed root's progress");
  }
  return JSON.parse(match[1]);
}

/** One app.js declaration, bounded by its closing line at column zero. */
function appDeclaration(pattern, label) {
  const match = appSource.match(pattern);
  if (!match) {
    throw new Error(`app.js ${label} is not extractable`);
  }
  return match[0];
}

function appFunctions(names) {
  return names.map((name) =>
    appDeclaration(
      new RegExp(`^(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?^\\}`, "m"),
      `function ${name}`,
    ),
  );
}

const treeShellSource = [
  appDeclaration(/^let _rootTreeRequestsInFlight = 0;$/m, "root tree request count"),
  appDeclaration(/^let _treeRetry = null;$/m, "root tree retry"),
  ...appFunctions(["filesMetadataBand", "loadTree"]),
].join("\n\n");

// app.js's index progress poll: its state, and the functions that poll, paint the row,
// and stop.
const progressPollSource = [
  appDeclaration(/^var indexProgressTimer = null;$/m, "progress timer"),
  appDeclaration(/^var indexProgressInFlight = false;$/m, "progress request flag"),
  appDeclaration(/^var indexProgressLastRendered = null;$/m, "progress last rendered"),
  ...appFunctions([
    "indexProgressIsActive",
    "indexProgressBucket",
    "renderIndexProgress",
    "shouldRenderIndexProgress",
    "stopIndexProgressPolling",
    "refreshIndexProgress",
    "startIndexProgressPolling",
  ]),
].join("\n\n");

// What the progress poll hands its answer to. None decides whether it polls again.
const PROGRESS_COLLABORATORS = `
var INDEX_PROGRESS_POLL_MS = 1000;
var INDEX_PROGRESS_UPDATE_FILES = 1024;
var _regroupingBy = null;
var quickFileCatalogFeed = {
  onIndexComplete() { __did("catalog: marked complete"); },
};
function isGitRevisionSource() { return false; }
function ensureTreeTruncationNote() { __did("tree: truncation note"); }
function announceScanCompletion() { __did("announced: the scan ended"); }
async function refreshTreeIfPendingTallies() { __did("tree: pending totals refreshed"); }
`;

// What loadTree hands an answer to once it has one. None decides anything about a retry;
// the paint records the rows it was given.
const TREE_COLLABORATORS = `
var _perf = { measure: (_label, fn) => fn(), measureAsync: (_label, fn) => fn() };
var knownFileCatalog = null;
var _inlineTreeBaseline = null;
var _lastTreeRender = null;
var _filteredTreeTotals = null;
function filesPanelUsesGroupedSource() { return false; }
function filesPanelUsesRecentSource() { return false; }
function loadGroupedTree() { throw new Error("the tree is not grouped here"); }
function renderInitialTreeRows() { return false; }
function treeUrl() { return "/api/tree?depth=2" + __treeFilter; }
function responsePerfMeta() { return {}; }
function observeFileAges() {}
function queryHtml() { return null; }
function renderServedRootHeading() {}
function rootTallyFromTopLevel() { return { newestMtime: null, files: null, size: null }; }
function startIndexProgressPolling() {}
function nullableDataValue(value) { return value; }
function updateRootDetailsStats() {}
function rootTotals() {
  return { fromSummary() {}, totals: () => null, keepsIgnoredLine: () => false };
}
function treeSummaryHtml() { return ""; }
function paintTreeSummary() {}
function treeTruncationNoteHtml() { return ""; }
function updateFilterTallies() { return false; }
function renderNavFilterBar() {}
function reconcileMountedTree() {}
function retryFailedExpandedSubtrees() {}
function scheduleRootSummaryRefresh() {}
function renderFilesFromTree() {
  __did("tree: painted " + _lastTreeRender.tree.map((node) => node.name).join(", "));
}
`;

function escapeText(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** An element as far as these scripts use one: attributes, text, children, and markup. */
class FakeElement {
  constructor(document, tag) {
    this.ownerDocument = document;
    this.tagName = tag.toUpperCase();
    this.id = "";
    this.className = "";
    this.attributes = new Map();
    this.children = [];
    this.parentNode = null;
    this.text = "";
    this.markup = "";
    this.rooted = false;
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  get textContent() {
    return this.text;
  }
  set textContent(value) {
    this.text = String(value);
  }
  get innerHTML() {
    return this.markup;
  }
  set innerHTML(value) {
    this.markup = String(value);
    this.children = [];
    this.ownerDocument.wrote(this, this.markup);
  }
  append(child) {
    child.remove();
    child.parentNode = this;
    this.children.push(child);
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
      this.parentNode = null;
    }
  }
  get isConnected() {
    return this.rooted || Boolean(this.parentNode?.isConnected);
  }
  get outerHTML() {
    const tag = this.tagName.toLowerCase();
    const attributes = [
      ...(this.className ? [["class", this.className]] : []),
      ...this.attributes,
    ].map(([name, value]) => ` ${name}="${escapeText(value).replace(/"/g, "&quot;")}"`);
    return `<${tag}${attributes.join("")}>${escapeText(this.text)}</${tag}>`;
  }
}

/**
 * The Files panel's index progress row (`#index-progress` in server.py's page): hidden
 * until a scan shows it, with its label. Each change it shows is a line of what the page
 * did.
 * @param {(line: string) => void} did
 */
function progressRow(did) {
  let hidden = true;
  let text = "Scanning…";
  const label = {
    get textContent() {
      return text;
    },
    set textContent(value) {
      if (String(value) !== text) {
        text = String(value);
        did(`#index-progress label: ${text}`);
      }
    },
  };
  return {
    id: "index-progress",
    querySelector: (selector) => (selector === ".index-progress-text" ? label : null),
    get hidden() {
      return hidden;
    },
    set hidden(value) {
      if (Boolean(value) !== hidden) {
        hidden = Boolean(value);
        did(hidden ? "#index-progress: hidden" : `#index-progress: shown, “${text}”`);
      }
    },
  };
}

/** Let every promise chain that needs no further input run. */
async function turns() {
  for (let round = 0; round < 20; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/** The answers a scenario's server gives, by kind. */
const answer = {
  ok: (body) => ({ status: 200, body }),
  retryable: (code, retryAfter) => ({ status: 503, code, retryAfter }),
  other: (status, body) => ({ status, body }),
};

function describeAnswer(given) {
  if (given.code) {
    const hint = given.retryAfter === null ? "no Retry-After" : `Retry-After ${given.retryAfter}`;
    return `${given.status} ${given.code}, ${hint}`;
  }
  return String(given.status);
}

function responseFor(given) {
  if (given.code) {
    const headers = new Headers({ "content-type": "application/json" });
    if (given.retryAfter !== null) {
      headers.set("Retry-After", String(given.retryAfter));
    }
    const body = {
      error: SENTENCES[given.code],
      code: given.code,
      retry_after_s: given.retryAfter,
    };
    served.set(describeAnswer(given), { "Retry-After": headers.get("Retry-After"), body });
    return new Response(JSON.stringify(body), { status: given.status, headers });
  }
  const text = typeof given.body === "string" ? given.body : JSON.stringify(given.body ?? {});
  return new Response(text, { status: given.status });
}

/**
 * One page: the production scripts in a fresh global, a server that answers each request
 * with the next answer its script gives for that route, and a clock that moves on request.
 *
 * @param {Record<string, Array<object>>} script each route's answers, in order; the last
 *   repeats once the others are used
 */
function createPage(script) {
  /** @type {string[]} */
  let did = [];
  const steps = [];
  const timers = new Map();
  let nextTimer = 0;
  let now = 0;
  const asked = new Map();
  const held = [];
  let retryLoaded = false;

  const document = {
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    removeEventListener: () => {},
    documentElement: {},
    createElement: (tag) => new FakeElement(document, tag),
    getElementById: (id) => byId.get(id) ?? null,
    wrote(element, markup) {
      if (element.id === "tree-content") {
        did.push(`#tree-content: ${markup}`);
      }
    },
  };
  const byId = new Map();
  for (const id of ["nav-metadata-files", "tree-content"]) {
    const element = new FakeElement(document, "div");
    element.id = id;
    element.rooted = true;
    byId.set(id, element);
  }
  byId.set(
    "index-progress",
    progressRow((line) => did.push(line)),
  );
  const band = byId.get("nav-metadata-files");

  const sandbox = {
    console: {
      log: () => {},
      error: (first) => did.push(`console: ${String(first)}`),
      warn: (first) => did.push(`console: ${String(first)}`),
    },
    Promise,
    Set,
    Map,
    WeakMap,
    Response,
    Headers,
    URL,
    URLSearchParams,
    AbortController,
    AbortSignal,
    DOMException,
    CustomEvent: class CustomEvent extends Event {
      constructor(type, init) {
        super(type);
        this.detail = init?.detail;
      }
    },
    Event,
    location: { origin: "http://127.0.0.1:8000", pathname: "/view/" },
    METABROWSER_SETTINGS: {},
    document,
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => true,
    setTimeout(callback, ms) {
      nextTimer += 1;
      timers.set(nextTimer, { due: now + ms, ms, callback });
      did.push(`timer: ${ms} ms`);
      return nextTimer;
    },
    clearTimeout(id) {
      if (timers.delete(id)) {
        did.push("timer: cleared");
      }
    },
    setInterval(callback, ms) {
      nextTimer += 1;
      timers.set(nextTimer, { due: now + ms, ms, every: ms, callback });
      did.push(`interval: every ${ms} ms`);
      return nextTimer;
    },
    clearInterval(id) {
      if (timers.delete(id)) {
        did.push("interval: cleared");
      }
    },
    fetch(url, init = {}) {
      const route = String(url).replace(sandbox.location.origin, "");
      const key = route.split("?")[0];
      if (init.signal?.aborted) {
        did.push(`GET ${route}: not sent, the request was aborted`);
        return Promise.reject(new DOMException("The request was aborted.", "AbortError"));
      }
      const answers = script[key];
      if (!answers) {
        throw new Error(`the script has no answer for ${route}`);
      }
      const count = asked.get(key) ?? 0;
      asked.set(key, count + 1);
      const given = answers[Math.min(count, answers.length - 1)];
      if (given.hold) {
        did.push(`GET ${route}: held`);
        return new Promise((resolve) => {
          held.push(() => {
            did.push(`GET ${route} → ${describeAnswer(given.hold)}`);
            resolve(responseFor(given.hold));
          });
        });
      }
      did.push(`GET ${route} → ${describeAnswer(given)}`);
      return Promise.resolve(responseFor(given));
    },
    MetabrowserAssets: {
      async ensureAsset(name) {
        if (name !== "inventory-retry") {
          throw new Error(`this page loads no ${name}`);
        }
        if (!retryLoaded) {
          retryLoaded = true;
          run("inventory-retry.js");
          did.push("loaded inventory-retry.js, the on-demand bundle");
        }
      },
      assetLoaded: (name) => name === "inventory-retry" && retryLoaded,
      ensureModule: () => Promise.reject(new Error("this page loads no module")),
    },
    __treeFilter: "",
    __did: (line) => did.push(line),
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  /** Run one production script whole, under its own path, as the browser runs it. */
  function run(name) {
    const file = path.join(staticDir, name);
    vm.runInContext(fs.readFileSync(file, "utf8"), sandbox, { filename: file });
  }
  for (const name of SDK_SCRIPTS) {
    run(name);
  }
  did = [];

  return {
    sandbox,
    steps,
    band,
    /** Load app.js's root tree loader, extracted verbatim, with its collaborators. */
    loadTreeShell() {
      vm.runInContext(`${TREE_COLLABORATORS}\n${treeShellSource}`, sandbox, {
        filename: "app.js (loadTree, extracted)",
      });
    },
    /** Load app.js's index progress poll, extracted verbatim, with its collaborators. */
    loadProgressPoll() {
      vm.runInContext(`${PROGRESS_COLLABORATORS}\n${progressPollSource}`, sandbox, {
        filename: "app.js (index progress poll, extracted)",
      });
    },
    /** Follow *promise*, a request the scenario made, and record how it ends. */
    settles(label, promise) {
      promise.then(
        (response) => {
          if (!(response instanceof Response)) {
            did.push(`${label}: settled`);
            return;
          }
          const html = sandbox.MetabrowserInventoryRetry?.failureHtml(response) ?? null;
          did.push(
            `${label}: answered ${response.status}` +
              (html ? `, its retries ended; the panel's failure: ${html}` : ""),
          );
        },
        (error) => did.push(`${label}: rejected, ${error.name}`),
      );
      return promise;
    },
    /** Move the clock by *ms*, running each timer that falls due, in order. */
    async elapse(ms) {
      const until = now + ms;
      for (;;) {
        const due = [...timers.entries()]
          .filter(([, timer]) => timer.due <= until)
          .sort((a, b) => a[1].due - b[1].due || a[0] - b[0])[0];
        if (!due) {
          break;
        }
        const [id, timer] = due;
        now = timer.due;
        if (timer.every) {
          // An interval stays until it is cleared, and falls due again a period later.
          timer.due += timer.every;
        } else {
          timers.delete(id);
        }
        did.push(`clock: ${timer.ms} ms passed`);
        timer.callback();
        await turns();
      }
      now = until;
    },
    /** Answer the oldest held request. */
    release() {
      held.shift()();
    },
    async step(name, action) {
      did = [];
      await action();
      await turns();
      const after = {
        status: band.children.map((note) => note.textContent),
        timers: [...timers.values()].map((timer) =>
          timer.every ? `every ${timer.ms} ms` : `${timer.ms} ms`,
        ),
      };
      steps.push({ step: name, did, after });
    },
  };
}

const TREE = "/api/tree";
const ROLLUP = "/api/rollup";

/** The production hook, as the shell's callers reach it. */
function hook(page) {
  return page.sandbox.MetabrowserPluginHost.fetchInventory;
}

async function movedVersionAnswersAtTheFirstRetry() {
  const page = createPage({
    [TREE]: [answer.retryable("inventory_version_moved", 1), answer.ok({ tree: [] })],
  });
  await page.step(
    "the tree is asked for while its version moves: the retry loads, and its first wait says nothing",
    () => {
      page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
    },
  );
  await page.step("a second later it asks again and is answered", () => page.elapse(1000));
  return { scenario: "a moved version answers at the first retry", steps: page.steps };
}

async function providerBeingReplacedSaysBusy() {
  const page = createPage({
    [TREE]: [
      answer.retryable("inventory_provider_failed", 1),
      answer.retryable("inventory_provider_failed", 1),
      answer.retryable("inventory_provider_failed", 1),
      answer.ok({ tree: [] }),
    ],
  });
  await page.step("the tree is asked for while the provider is replaced", () => {
    page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
  });
  await page.step("the first retry is not answered either: the band says the index is busy", () =>
    page.elapse(1000),
  );
  await page.step("nor the second: the line stays as it was", () => page.elapse(1000));
  await page.step("the third is answered, and the line goes", () => page.elapse(1000));
  return { scenario: "a provider being replaced says the index is busy", steps: page.steps };
}

async function attemptsRunOut() {
  const page = createPage({ [TREE]: [answer.retryable("inventory_version_moved", 1)] });
  await page.step("the tree is asked for, and every answer says the version moved", () => {
    page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
  });
  await page.step("the clock runs until the retries end", () => page.elapse(60_000));
  return {
    scenario: "every attempt is used, and the last answer stands with the server's sentence",
    steps: page.steps,
  };
}

async function unavailableRootSaysSoAtOnce() {
  const page = createPage({
    [TREE]: [answer.retryable("inventory_unavailable", 120), answer.ok({ tree: [] })],
  });
  await page.step(
    "the tree is asked for on a root left failed, which the server probes again in two minutes",
    () => {
      page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
    },
  );
  await page.step("the clamped wait ends, the server probed early, and the tree answers", () =>
    page.elapse(120_000),
  );
  return {
    scenario: "a root left failed says so at once, and a long Retry-After is clamped",
    steps: page.steps,
  };
}

async function noRetryAfterStandsAtOnce() {
  const page = createPage({ [TREE]: [answer.retryable("inventory_unavailable", null)] });
  await page.step(
    "the tree is asked for on an inventory that is closed, which nothing reopens: no Retry-After, and it stands at once",
    () => {
      page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
    },
  );
  return { scenario: "an answer with no Retry-After stands at once", steps: page.steps };
}

async function retrySignalEndsTheWait() {
  const page = createPage({ [TREE]: [answer.retryable("inventory_provider_failed", 1)] });
  const retry = new page.sandbox.AbortController();
  await page.step("the tree is asked for while the provider is replaced", () => {
    page.settles(
      "tree",
      hook(page)("/api/tree?depth=2", undefined, { signal: retry.signal, host: page.band }),
    );
  });
  await page.step("its first retry is not answered: the band says the index is busy", () =>
    page.elapse(1000),
  );
  await page.step("a newer load ends its retries: the timer and the line go at once", () =>
    retry.abort(),
  );
  await page.step("time passes: nothing more is asked", () => page.elapse(60_000));
  return { scenario: "a newer load ends the older one's wait", steps: page.steps };
}

async function requestSignalEndsTheWait() {
  const page = createPage({ [TREE]: [answer.retryable("inventory_unavailable", 20)] });
  const request = new page.sandbox.AbortController();
  await page.step("the tree is asked for on a root left failed", () => {
    page.settles(
      "tree",
      hook(page)("/api/tree?depth=2", { signal: request.signal }, { host: page.band }),
    );
  });
  await page.step("the request itself is aborted, as a disposed view's is", () => request.abort());
  await page.step("time passes: nothing more is asked", () => page.elapse(60_000));
  return { scenario: "the request's own signal ends its retries", steps: page.steps };
}

async function supersededBeforeItsAnswer() {
  const page = createPage({
    [TREE]: [{ hold: answer.retryable("inventory_version_moved", 1) }],
  });
  const retry = new page.sandbox.AbortController();
  await page.step("the tree is asked for, and the server holds its answer", () => {
    page.settles(
      "tree",
      hook(page)("/api/tree?depth=2", undefined, { signal: retry.signal, host: page.band }),
    );
  });
  await page.step("a newer load ends its retries before the answer arrives", () => retry.abort());
  await page.step("the held answer says the version moved: it waits for nothing", () =>
    page.release(),
  );
  return { scenario: "a load ended before its 503 arrives never waits", steps: page.steps };
}

async function otherAnswersPassThrough() {
  const page = createPage({
    "/api/other-503": [answer.other(503, { error: "Busy", code: "server_busy" })],
    "/api/not-json": [answer.other(503, "Service Unavailable")],
    "/api/server-error": [answer.other(500, { error: "Could not read the folder", code: "x" })],
    "/api/fine": [answer.ok({ ok: true })],
  });
  await page.step("an answer that is not a 503 does not load the retry", async () => {
    await page.settles("fine", hook(page)("/api/fine"));
    await page.settles("server error", hook(page)("/api/server-error"));
  });
  await page.step("a 503 that is not the inventory's stands as it came", async () => {
    await page.settles("another 503", hook(page)("/api/other-503", undefined, { host: page.band }));
    await page.settles("a 503 with no JSON", hook(page)("/api/not-json"));
  });
  return { scenario: "answers that are not the inventory's pass through", steps: page.steps };
}

async function twoLoadsShareOneLine() {
  const page = createPage({
    [TREE]: [
      answer.retryable("inventory_provider_failed", 1),
      answer.retryable("inventory_provider_failed", 1),
      answer.ok({ tree: [] }),
    ],
    [ROLLUP]: [answer.retryable("inventory_unavailable", 10), answer.ok({ node: {} })],
  });
  await page.step("the tree and the folder's totals are both asked for", () => {
    page.settles("tree", hook(page)("/api/tree?depth=2", undefined, { host: page.band }));
    page.settles("rollup", hook(page)("/api/rollup?path=", undefined, { host: page.band }));
  });
  await page.step("a second passes: the tree's retry is not answered, and its line is shown", () =>
    page.elapse(1000),
  );
  await page.step("the tree's next retry is answered: the totals' line is shown again", () =>
    page.elapse(1000),
  );
  await page.step("the totals' wait ends and they are answered: the note goes", () =>
    page.elapse(8000),
  );
  return { scenario: "two waiting requests share the band's one status line", steps: page.steps };
}

async function filesTreeLoads() {
  const page = createPage({
    [TREE]: [
      answer.retryable("inventory_provider_failed", 1),
      answer.retryable("inventory_provider_failed", 1),
      answer.ok({ tree: [{ name: "docs" }, { name: "README.md" }], tally_cache_status: "done" }),
    ],
  });
  page.loadTreeShell();
  await page.step("the Files tree loads while the provider is replaced", () => {
    page.settles("loadTree", page.sandbox.loadTree());
  });
  await page.step("the first retry is not answered: the band says the index is busy", () =>
    page.elapse(1000),
  );
  await page.step("the second is answered: the tree paints, and the line goes", () =>
    page.elapse(1000),
  );
  return { scenario: "the Files tree paints once a retry is answered", steps: page.steps };
}

async function filesTreeRetriesRunOut() {
  const page = createPage({ [TREE]: [answer.retryable("inventory_version_moved", 1)] });
  page.loadTreeShell();
  await page.step("the Files tree loads, and every answer says the version moved", () => {
    page.settles("loadTree", page.sandbox.loadTree());
  });
  await page.step("the retries end: the panel says what the server said, with the one remedy", () =>
    page.elapse(60_000),
  );
  return {
    scenario: "the Files tree whose retries run out shows the server's sentence",
    steps: page.steps,
  };
}

async function newerTreeLoadEndsTheOlder() {
  const page = createPage({
    [TREE]: [
      answer.retryable("inventory_provider_failed", 1),
      answer.retryable("inventory_provider_failed", 1),
      answer.ok({ tree: [{ name: "notes.md" }], tally_cache_status: "done" }),
    ],
  });
  page.loadTreeShell();
  await page.step("the Files tree loads while the provider is replaced", () => {
    page.settles("first load", page.sandbox.loadTree());
  });
  await page.step("its first retry is not answered: the band says the index is busy", () =>
    page.elapse(1000),
  );
  await page.step(
    "the reader filters to Markdown: the newer load ends the older's retries and paints",
    () => {
      page.sandbox.__treeFilter = "&types=.md";
      page.settles("newer load", page.sandbox.loadTree());
    },
  );
  await page.step("time passes: the older load asks nothing more and paints nothing", () =>
    page.elapse(60_000),
  );
  return { scenario: "a newer Files tree load ends the older one's retries", steps: page.steps };
}

async function folderTotalsWatchDisposed() {
  const page = createPage({ [ROLLUP]: [answer.retryable("inventory_provider_failed", 1)] });
  const errors = [];
  let watch = null;
  await page.step("a folder view watches its totals while the provider is replaced", () => {
    watch = page.sandbox.metabrowser.watchRollup(
      "docs",
      { onError: (error) => errors.push(error.name) },
      () => page.sandbox.__did("folder view: totals drawn"),
    );
  });
  await page.step("the view is replaced, and its watch disposed, while it waits", () => {
    watch.dispose();
  });
  await page.step("time passes: nothing more is asked, and the view is told nothing", async () => {
    await page.elapse(60_000);
    page.sandbox.__did(`folder view: ${errors.length} errors reported`);
  });
  return {
    scenario: "a folder view's totals stop retrying when the view is disposed",
    steps: page.steps,
  };
}

async function failedRootEndsTheProgressPoll() {
  const failed = failedRootProgress();
  const page = createPage({
    "/api/index/progress": [
      // While the supervisor reopens the root the server says it is scanning
      // (`_unserved_progress` in events_route.py), and then that it failed.
      answer.ok({ ...failed, status: "scanning", active: true }),
      answer.ok(failed),
    ],
  });
  page.loadProgressPoll();
  await page.step("the progress poll starts while the supervisor reopens the root", () => {
    page.sandbox.startIndexProgressPolling();
  });
  await page.step(
    "the root is left failed: its 200 ends the poll and the row, and no retry loads",
    () => page.elapse(1000),
  );
  await page.step("time passes: nothing more is asked", () => page.elapse(60_000));
  return { scenario: FAILED_ROOT_PROGRESS, steps: page.steps };
}

const FAILED_ROOT_PROGRESS = "a root left failed ends the progress poll and shows no scan";

async function main() {
  const limits = createPage({}).sandbox;
  await limits.MetabrowserAssets.ensureAsset("inventory-retry");
  const transcript = {
    limits: { ...limits.MetabrowserInventoryRetry.limits },
    scenarios: [
      await movedVersionAnswersAtTheFirstRetry(),
      await providerBeingReplacedSaysBusy(),
      await attemptsRunOut(),
      await unavailableRootSaysSoAtOnce(),
      await noRetryAfterStandsAtOnce(),
      await retrySignalEndsTheWait(),
      await requestSignalEndsTheWait(),
      await supersededBeforeItsAnswer(),
      await otherAnswersPassThrough(),
      await twoLoadsShareOneLine(),
      await filesTreeLoads(),
      await filesTreeRetriesRunOut(),
      await newerTreeLoadEndsTheOlder(),
      await folderTotalsWatchDisposed(),
      await failedRootEndsTheProgressPoll(),
    ],
    answers: Object.fromEntries(served),
  };
  console.log(JSON.stringify(transcript, null, 2));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
