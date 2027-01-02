// Browserless session: root view-header repository standing (`RP-3 = A`),
// shared `mb.objects` projections (`"git-pulse"` and `"repo-metadata"`),
// deterministic panel ordering (`overview-registry.js`), and the `Repository Pulse`
// Overview panel (`RP-1 = B`, `repo-pulse-panel.js`) on exact production sources.
//
// `node tests/dom/repo-pulse-session.js` prints one JSON record,
// `node tests/dom/repo-pulse-session.js identities` prints Overview's asks about its top
// contributors' GitHub accounts as stories, and
// `node tests/dom/repo-pulse-session.js highlights` pins `selectOverviewEvents`
// tier filtering and verb-first Overview rows. `tests/test_repo_pulse_session.py` holds
// all three to invariants and `tests/golden/cli-ui-repo-pulse.tryscript.md` pins the
// transcripts.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const recorded = require("./contributors-recorded-server.js");

const repoRoot = path.resolve(__dirname, "../..");
// Which record to print: the session's steps, or the `identities` stories.
const PART = process.argv[2] ?? "steps";

// The folder plugin's ES modules have no package.json saying they are modules, which the
// browser never asks about. Keep Node's checkout-specific warning out of the transcript.
const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const viewHeaderFile = path.join(repoRoot, "src/metabrowser/static/view-header.js");
const sourcePinGuardFile = path.join(repoRoot, "src/metabrowser/static/source-pin-guard.js");
const viewCompositionFile = path.join(repoRoot, "src/metabrowser/static/view-composition.js");
const registryFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/overview-registry.js",
);
const overviewFile = path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/overview.js");
const pulsePanelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js",
);
const timelineChartFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/pulse-timeline-chart.js",
);

function createMiniDocument(rootKind = "git") {
  /** @param {string} tag */
  const createElement = (tag) => {
    const attrs = new Map();
    const classes = new Set();
    const listeners = new Map();
    const styleProps = new Map();
    const dataset = {};
    /** @type {any} */
    const node = {
      nodeType: 1,
      tagName: String(tag).toUpperCase(),
      ownerDocument: null,
      parentNode: null,
      childNodes: [],
      hidden: false,
      isConnected: true,
      dataset,
      _innerHTML: "",
      _textContent: "",
      get className() {
        return [...classes].join(" ");
      },
      set className(val) {
        classes.clear();
        for (const c of String(val).split(/\s+/).filter(Boolean)) {
          classes.add(c);
        }
      },
      classList: {
        add: (...names) => {
          for (const n of names) {
            if (n) {
              classes.add(n);
            }
          }
        },
        remove: (...names) => {
          for (const n of names) {
            classes.delete(n);
          }
        },
        toggle: (n, force) => {
          if (force === undefined ? !classes.has(n) : Boolean(force)) {
            classes.add(n);
          } else {
            classes.delete(n);
          }
        },
        contains: (n) => classes.has(n),
      },
      style: {
        setProperty(name, value) {
          styleProps.set(name, String(value));
        },
        getPropertyValue(name) {
          return styleProps.get(name) ?? "";
        },
      },
      setAttribute(name, value) {
        attrs.set(name, String(value));
        if (name.startsWith("data-")) {
          const prop = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
          dataset[prop] = String(value);
        }
      },
      getAttribute(name) {
        return attrs.has(name) ? attrs.get(name) : null;
      },
      hasAttribute(name) {
        return attrs.has(name);
      },
      removeAttribute(name) {
        attrs.delete(name);
      },
      addEventListener(type, fn) {
        if (!listeners.has(type)) {
          listeners.set(type, new Set());
        }
        listeners.get(type).add(fn);
      },
      removeEventListener(type, fn) {
        listeners.get(type)?.delete(fn);
      },
      dispatchEvent(event) {
        for (const fn of [...(listeners.get(event.type) ?? [])]) {
          fn(event);
        }
        return !event.defaultPrevented;
      },
      get children() {
        return node.childNodes.filter((c) => c && c.nodeType === 1);
      },
      get lastElementChild() {
        const els = node.children;
        return els.length > 0 ? els[els.length - 1] : null;
      },
      get textContent() {
        if (node.childNodes.length === 0) {
          return node._textContent;
        }
        return node.childNodes.map((c) => (c.nodeType === 3 ? c.data : c.textContent)).join("");
      },
      set textContent(val) {
        node.childNodes = [];
        node._innerHTML = "";
        node._textContent = String(val);
      },
      get innerHTML() {
        return node._innerHTML;
      },
      set innerHTML(val) {
        node.childNodes = [];
        node._textContent = "";
        node._innerHTML = String(val);
      },
      appendChild(child) {
        if (child.parentNode) {
          child.parentNode.removeChild(child);
        }
        child.parentNode = node;
        node.childNodes.push(child);
        return child;
      },
      insertBefore(child, ref) {
        if (child.parentNode) {
          child.parentNode.removeChild(child);
        }
        child.parentNode = node;
        if (!ref) {
          node.childNodes.push(child);
          return child;
        }
        const idx = node.childNodes.indexOf(ref);
        if (idx >= 0) {
          node.childNodes.splice(idx, 0, child);
        } else {
          node.childNodes.push(child);
        }
        return child;
      },
      removeChild(child) {
        const idx = node.childNodes.indexOf(child);
        if (idx >= 0) {
          node.childNodes.splice(idx, 1);
          child.parentNode = null;
        }
        return child;
      },
      get parentElement() {
        return node.parentNode && node.parentNode.nodeType === 1 ? node.parentNode : null;
      },
      remove() {
        if (node.parentNode) {
          node.parentNode.removeChild(node);
        }
      },
      append(...items) {
        for (const item of items) {
          if (typeof item === "string") {
            node.appendChild(doc.createTextNode(item));
          } else if (item) {
            node.appendChild(item);
          }
        }
      },
      replaceChildren(...items) {
        for (const old of [...node.childNodes]) {
          node.removeChild(old);
        }
        node._innerHTML = "";
        node._textContent = "";
        node.append(...items);
      },
      closest(selector) {
        const clsMatch = /^\.([a-zA-Z0-9_-]+)$/.exec(selector);
        const attrMatch = /^\[([a-zA-Z0-9_-]+)\]$/.exec(selector);
        if (!clsMatch && !attrMatch) {
          return null;
        }
        let cur = node;
        while (cur) {
          if (
            clsMatch ? cur.classList?.contains?.(clsMatch[1]) : cur.hasAttribute?.(attrMatch[1])
          ) {
            return cur;
          }
          cur = cur.parentNode;
        }
        return null;
      },
      contains(other) {
        let cur = other;
        while (cur) {
          if (cur === node) {
            return true;
          }
          cur = cur.parentNode;
        }
        return false;
      },
      querySelector(selector) {
        const all = node.querySelectorAll(selector);
        return all[0] ?? null;
      },
      querySelectorAll(selector) {
        if (selector === ':scope > [data-active-view="true"]') {
          return node.children.filter((c) => c.getAttribute("data-active-view") === "true");
        }
        if (selector === ":scope > [data-plugin-view]") {
          return node.children.filter((c) => c.hasAttribute("data-plugin-view"));
        }
        const results = [];
        const clsMatch = /^\.([a-zA-Z0-9_-]+)$/.exec(selector);
        const attrMatch = /^\[([a-zA-Z0-9_-]+)\]$/.exec(selector);
        const tagMatch = /^[a-zA-Z]+$/.exec(selector);
        const walk = (el) => {
          for (const child of el.childNodes) {
            if (child?.nodeType !== 1) {
              continue;
            }
            if (clsMatch && child.classList.contains(clsMatch[1])) {
              results.push(child);
            } else if (attrMatch && child.hasAttribute(attrMatch[1])) {
              results.push(child);
            } else if (tagMatch && child.tagName === selector.toUpperCase()) {
              results.push(child);
            }
            walk(child);
          }
        };
        walk(node);
        return results;
      },
    };
    node.ownerDocument = doc;
    return node;
  };

  let currentRootKind = rootKind;
  const doc = {
    baseURI: "http://localhost/view/",
    createElement,
    createTextNode(data) {
      return { nodeType: 3, data: String(data), parentNode: null };
    },
    addEventListener() {},
    documentElement: { getAttribute: () => null },
    body: { append() {} },
    head: { append() {} },
    cookie: "",
    setRootKind(next) {
      currentRootKind = next;
    },
    getElementById(id) {
      if (id === "header-root-kind" && currentRootKind !== null) {
        return {
          getAttribute(name) {
            return name === "data-root-kind" ? currentRootKind : null;
          },
        };
      }
      return null;
    },
    querySelector() {
      return null;
    },
  };
  return doc;
}

function makeResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

const turn = () => new Promise((resolve) => setImmediate(resolve));

/** Poll *predicate* every 5 ms until it holds, failing with *label* after *timeoutMs*. */
async function waitUntil(predicate, label, timeoutMs = 5000) {
  const deadline = Date.now() + timeoutMs;
  while (!predicate()) {
    if (Date.now() >= deadline) {
      throw new Error(`Timed out waiting for ${label}`);
    }
    await new Promise((r) => setTimeout(r, 5));
  }
  await turn();
}

/**
 * Overview's standing ask for its top contributors' GitHub identities, as stories.
 *
 * The production panel, store, and `github-contributors` source run against the recorded
 * contributors server on its recorded clock (`contributors-recorded-server.js`). Each
 * scene prints the requests since the one before and the Top Contributors rows.
 */
async function overviewIdentityStories(sandbox, pulseMod) {
  const { ALICE, BOB, FAE, FRESHNESS_WINDOW_MS, T0, gitIdOf, settle } = recorded;
  const topContributor = (name, oid, commits, share) => ({
    type: "contributor",
    id: gitIdOf(oid),
    href: `/view/#contributor=${gitIdOf(oid)}`,
    title: name,
    updated_at: "2026-12-18T10:00:00Z",
    actor: { name, login: null, avatar_url: null },
    commits,
    share,
    last_commit_at: "2026-12-18T10:00:00Z",
    sample_commit_oid: oid,
  });
  const pulse = {
    is_repo: true,
    generation: "g-identities",
    scope: "default",
    window: "all",
    default_branch: "main",
    progress: { state: "ready", commits_scanned: 12, truncated: false },
    totals: { commits_default: 12, commits_all: 12, branches: 1, tags: 0, contributors_total: 3 },
    timeframe: {
      first_commit_at: "2026-11-23T09:00:00Z",
      last_commit_at: "2026-12-18T10:00:00Z",
    },
    cadence: { unit: "week", buckets: [] },
    active_branches: [],
    top_contributors: [
      topContributor("Alice", ALICE, 7, 0.5833),
      topContributor("Bob", BOB, 3, 0.25),
      topContributor("Fae", FAE, 2, 0.1667),
    ],
  };

  /**
   * Mount the panel in an Overview tab of its own, in view unless *inView* is false,
   * against a server *prepare* has set up.
   */
  async function openOverview({ inView = true } = {}, prepare = () => {}) {
    const clock = recorded.createRecordedClock();
    const idDoc = createMiniDocument("git");
    const idSandbox = createSdkSandbox({
      document: idDoc,
      Date: clock.Date,
      METABROWSER_REPOSITORY_CONTEXT: sandbox.METABROWSER_REPOSITORY_CONTEXT,
    });
    const server = recorded.createContributorsServer(clock, recorded.knownToGitHub());
    prepare(server);
    const idStoreApi = idSandbox.MetabrowserObjectStore;
    const idStore = idStoreApi.createObjectStore({
      getScope: () => ({ revision: "rev-identities", repository: "github.com/octo/demo" }),
      now: clock.now,
      setTimeout: clock.setTimeout,
      clearTimeout: clock.clearTimeout,
      isVisible: () => true,
      whenVisible: () => () => {},
    });
    idStoreApi.registerPulseProjections(idStore, {
      fetch: async (url, init = {}) => {
        const answer = await server.fetch(url, init);
        if (answer !== null) {
          return answer;
        }
        return String(url).startsWith("/api/git/pulse?")
          ? makeResponse(200, pulse)
          : makeResponse(500, { error: "not under test" });
      },
      now: clock.now,
      setTimeout: clock.setTimeout,
      clearTimeout: clock.clearTimeout,
    });
    const previous = { window: globalThis.window, document: globalThis.document };
    globalThis.window = idSandbox;
    globalThis.document = idDoc;
    // The shell says which tab is in view (`setActiveView` in view-composition.js).
    const tabContent = idDoc.createElement("div");
    tabContent.setAttribute("data-tab-content", "overview");
    const panelEl = idDoc.createElement("div");
    tabContent.append(panelEl);
    const show = async (active) => {
      idSandbox.MetabrowserViewState.setActive(tabContent, active);
      await settle();
    };
    await show(inView);
    const panelHandle = pulseMod.mountRepoPulsePanel(
      panelEl,
      { path: "" },
      { root: true, isGithub: true },
      Object.assign(Object.create(idSandbox.metabrowser), {
        objects: idStore,
        fileCatalog: {
          snapshot: () => ({ complete: true, files: [] }),
          subscribe: () => () => {},
        },
      }),
      {},
    );
    await settle();
    return {
      clock,
      server,
      show,
      /** The page's own Refresh, as the shell calls it on the view in front. */
      async refresh() {
        void panelHandle.refresh();
        await settle();
      },
      look: (when) => ({
        when,
        inView: idSandbox.MetabrowserViewState.isActive(tabContent),
        asked: server.asked(),
        rows: panelEl.querySelectorAll(".repo-pulse-contributor-row").map((row) => {
          const login = row.querySelector(".repo-pulse-contributor-login");
          return [row.querySelector(".actor-name")?.textContent, !login.hidden && login.textContent]
            .filter(Boolean)
            .join(" ");
        }),
      }),
      close() {
        panelHandle.dispose();
        globalThis.window = previous.window;
        globalThis.document = previous.document;
      },
    };
  }

  const identityStories = [];
  const tell = async (story, opening, scenesOf) => {
    const overview = await openOverview(...opening);
    const scenes = [];
    try {
      await scenesOf(overview, scenes);
    } finally {
      overview.close();
    }
    identityStories.push({ story, scenes });
  };

  await tell("in view, Overview asks as the reader's page", [], async (overview, scenes) => {
    scenes.push(overview.look("Overview opens"));
    await overview.clock.advance(2500);
    scenes.push(overview.look("GitHub has answered"));
  });

  await tell(
    "a job fails, and Overview asks again when the backoff lifts",
    [
      {},
      (server) => {
        server.githubDown = true;
      },
    ],
    async (overview, scenes) => {
      await overview.clock.advance(2500);
      scenes.push(overview.look("Overview opens and its job fails"));
      overview.server.githubDown = false;
      await overview.clock.moveTo(T0 + 2000 + FRESHNESS_WINDOW_MS - 1000);
      scenes.push(overview.look("a second before the backoff lifts"));
      await overview.clock.advance(3500);
      scenes.push(overview.look("the backoff lifts"));
    },
  );

  await tell(
    "a reader's Refresh is the ask: Overview puts no question of its own after it",
    [{}],
    async (overview, scenes) => {
      await overview.clock.advance(2500);
      scenes.push(overview.look("GitHub has answered"));
      await overview.refresh();
      await overview.clock.advance(2500);
      scenes.push(overview.look("the reader refreshes the page"));
    },
  );

  {
    /** @type {() => void} */
    let arrive = () => {};
    await tell(
      "Overview's ask gets no answer, then the reader's Refresh fails at GitHub: Overview asks again when that backoff lifts",
      [
        {},
        (server) => {
          arrive = server.delayNextPost();
        },
      ],
      async (overview, scenes) => {
        overview.server.lost = "no answer";
        arrive();
        await settle();
        scenes.push(overview.look("the server stops as Overview asks"));
        overview.server.lost = null;
        overview.server.githubDown = true;
        await overview.refresh();
        await overview.clock.advance(2500);
        scenes.push(
          overview.look("the server is back and GitHub is not: the reader refreshes the page"),
        );
        overview.server.githubDown = false;
        await overview.clock.moveTo(T0 + 2000 + FRESHNESS_WINDOW_MS + 3500);
        scenes.push(overview.look("the backoff lifts"));
      },
    );
  }

  await tell(
    "behind another tab Overview asks speculatively, and in view as the reader's page",
    [
      { inView: false },
      (server) => {
        server.shareSpent = true;
      },
    ],
    async (overview, scenes) => {
      scenes.push(
        overview.look("Overview is kept behind another tab, the speculative share spent"),
      );
      await overview.show(true);
      await overview.clock.advance(2500);
      scenes.push(overview.look("the reader opens Overview"));
    },
  );

  return identityStories;
}

async function main() {
  const doc = createMiniDocument("git");
  const windowListeners = new Map();
  const sandbox = createSdkSandbox({
    document: doc,
    METABROWSER_REPOSITORY_CONTEXT: {
      provider: "github",
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
    },
    addEventListener(type, fn) {
      if (!windowListeners.has(type)) {
        windowListeners.set(type, new Set());
      }
      windowListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      windowListeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      for (const fn of [...(windowListeners.get(event.type) ?? [])]) {
        fn(event);
      }
      return true;
    },
  });
  vm.runInContext(fs.readFileSync(viewHeaderFile, "utf8"), sandbox, { filename: viewHeaderFile });

  // Expose the sandbox globals on globalThis for real ES module imports so V8 coverage tracks them.
  globalThis.window = sandbox;
  globalThis.document = doc;
  globalThis.HTMLElement = Object;

  const registryMod = await import(pathToFileURL(registryFile).href);
  const overviewMod = await import(pathToFileURL(overviewFile).href);
  const pulseMod = await import(pathToFileURL(pulsePanelFile).href);
  const timelineMod = await import(pathToFileURL(timelineChartFile).href);

  if (PART === "identities") {
    const stories = await overviewIdentityStories(sandbox, pulseMod);
    process.stdout.write(`${JSON.stringify({ stories }, null, 2)}\n`);
    return;
  }
  if (PART === "highlights") {
    const storeApi = sandbox.MetabrowserObjectStore;
    const mb = sandbox.metabrowser;
    const prevDoc = globalThis.document;
    const p3Doc = createMiniDocument("git");
    globalThis.document = p3Doc;
    try {
      const mixedFeed = [
        {
          type: "event",
          id: "ref/refs/heads/feat/a/branch-created@2026-12-29T12:10:00Z",
          kind: "branch-created",
          tier: 3,
          verb: "created branch",
          title: "feat/a",
          href: "/commit/1111111111111111111111111111111111111111",
          updated_at: "2026-12-29T12:10:00Z",
          subject: { type: "ref", id: "refs/heads/feat/a" },
          detail: { branch: "feat/a" },
        },
        {
          type: "event",
          id: "pull-stack/12/stack-merged@2026-12-29T12:08:00Z",
          kind: "stack-merged",
          tier: 1,
          verb: "landed stack",
          title: "Stack #12 · Unified events model",
          href: "/stack/12",
          updated_at: "2026-12-29T12:08:00Z",
          actor: {
            name: "Alice Octocat",
            login: "OctoAlice",
            avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          },
          subject: { type: "pull-stack", id: "12" },
          associated_count: 15,
          detail: {
            stack_number: 12,
            base_ref: "main",
            pr_count: 5,
            comments_count: 6,
          },
        },
        {
          type: "event",
          id: "pull-request/42/merged@2026-12-29T12:06:00Z",
          kind: "merged",
          tier: 1,
          verb: "merged",
          title: "Enclose wrapped button text and align Overview rows",
          href: "/pull/42",
          updated_at: "2026-12-29T12:06:00Z",
          actor: {
            name: "Alice Octocat",
            login: "OctoAlice",
            avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          },
          subject: { type: "pull-request", id: "42" },
          associated_count: 2,
          detail: { number: 42, base_ref: "main", comments_count: 4 },
        },
        {
          type: "event",
          id: "ref/refs/heads/feat/old/branch-deleted@2026-12-29T12:05:00Z",
          kind: "branch-deleted",
          tier: 3,
          verb: "deleted branch",
          title: "feat/old",
          href: "/view/",
          updated_at: "2026-12-29T12:05:00Z",
          subject: { type: "ref", id: "refs/heads/feat/old" },
          detail: { branch: "feat/old" },
        },
        {
          type: "event",
          id: "commit/deadbeef/commit@2026-12-29T12:04:00Z",
          kind: "commit",
          tier: 2,
          verb: "committed",
          title: "Subsumed merge commit",
          href: "/commit/deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
          updated_at: "2026-12-29T12:04:00Z",
          subject: { type: "commit", id: "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef" },
          subsumed_by: { type: "event", id: "pull-request/42/merged@2026-12-29T12:06:00Z" },
          detail: {
            parent_event: {
              type: "event",
              id: "pull-request/42/merged@2026-12-29T12:06:00Z",
              kind: "merged",
              href: "/pull/42",
            },
          },
        },
        {
          type: "event",
          id: "pull-request/43/opened@2026-12-29T12:03:00Z",
          kind: "opened",
          tier: 1,
          verb: "opened draft",
          title: "Draft follow-up cleanup",
          href: "/pull/43",
          updated_at: "2026-12-29T12:03:00Z",
          actor: { name: "Bob", login: "bob", avatar_url: null },
          subject: { type: "pull-request", id: "43" },
          detail: { number: 43, draft: true, comments_count: 0 },
        },
        {
          type: "event",
          id: "release/RE_2/release@2026-12-29T12:02:00Z",
          kind: "release",
          tier: 1,
          verb: "published release",
          title: "Demo 2.0",
          href: "/view/",
          updated_at: "2026-12-29T12:02:00Z",
          actor: { name: "Alice Octocat", login: "OctoAlice", avatar_url: null },
          subject: { type: "release", id: "RE_2" },
          associated_count: 1,
          detail: { tag_name: "v2.0.0", is_prerelease: false },
        },
        {
          type: "event",
          id: "issue/9/issue-closed@2026-12-29T12:01:00Z",
          kind: "issue-closed",
          tier: 1,
          verb: "completed issue",
          title: "Older completed issue beyond 4-row cap",
          href: "/issue/9",
          updated_at: "2026-12-29T12:01:00Z",
          subject: { type: "issue", id: "9" },
          detail: { number: 9, state_reason: "completed", comments_count: 3 },
        },
        {
          type: "event",
          id: "commit/abcdef01/commit@2026-12-29T12:00:00Z",
          kind: "commit",
          tier: 2,
          verb: "committed",
          title: "Standalone direct commit",
          href: "/commit/abcdef0123456789abcdef0123456789abcdef01",
          updated_at: "2026-12-29T12:00:00Z",
          subject: { type: "commit", id: "abcdef0123456789abcdef0123456789abcdef01" },
          detail: { branch: "main" },
        },
      ];

      const tier1Selection = pulseMod
        .selectOverviewEvents(mixedFeed)
        .map((r) => `${r.kind}:${r.id}`);
      assert.equal(tier1Selection.length, pulseMod.OVERVIEW_PREVIEW_LIMIT);

      const sparseWithNoise = [
        mixedFeed[0],
        mixedFeed[8],
        mixedFeed[2],
        mixedFeed[3],
        {
          type: "event",
          id: "ref/refs/tags/v2.0.0-rc1/tag-created@2026-12-29T12:09:00Z",
          kind: "tag-created",
          tier: 2,
          title: "v2.0.0-rc1",
          href: "/commit/2222222222222222222222222222222222222222",
          updated_at: "2026-12-29T12:09:00Z",
          subject: { type: "ref", id: "refs/tags/v2.0.0-rc1" },
          detail: { tag_name: "v2.0.0-rc1", oid: "2222222222222222222222222222222222222222" },
        },
      ];
      const sparseSelection = pulseMod
        .selectOverviewEvents(sparseWithNoise)
        .map((r) => `${r.kind}@${r.updated_at}`);

      const localGitMixed = [
        {
          type: "event",
          id: "ref/refs/heads/feat/local/ref-moved@2026-12-29T11:10:00Z",
          kind: "ref-moved",
          title: "feat/local",
          href: "/commit/3333333333333333333333333333333333333333",
          updated_at: "2026-12-29T11:10:00Z",
          subject: { type: "ref", id: "refs/heads/feat/local" },
          detail: { branch: "feat/local" },
        },
        {
          type: "event",
          id: "ref/refs/tags/v1.0.0/tag-created@2026-12-29T11:05:00Z",
          kind: "tag-created",
          title: "v1.0.0",
          href: "/commit/4444444444444444444444444444444444444444",
          updated_at: "2026-12-29T11:05:00Z",
          subject: { type: "ref", id: "refs/tags/v1.0.0" },
          detail: { tag_name: "v1.0.0" },
        },
        {
          type: "event",
          id: "commit/55555555/commit@2026-12-29T11:00:00Z",
          kind: "commit",
          title: "Local commit on trunk",
          href: "/commit/5555555555555555555555555555555555555555",
          updated_at: "2026-12-29T11:00:00Z",
          subject: { type: "commit", id: "5555555555555555555555555555555555555555" },
          detail: { branch: "trunk" },
        },
      ];
      const localGitMixedSelection = pulseMod
        .selectOverviewEvents(localGitMixed)
        .map((r) => `${r.kind}:${r.title}`);
      const branchOnlyFallback = pulseMod
        .selectOverviewEvents([mixedFeed[0], mixedFeed[3]])
        .map((r) => `${r.kind}:${r.title}`);

      let p3Comments = 4;
      const p3NavCalls = [];
      const p3Store = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-p3", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(p3Store, {
        fetch: async (url) => {
          const u = String(url);
          if (u.startsWith("/api/updates")) {
            const rows = mixedFeed.map((row) =>
              row.id === "pull-request/42/merged@2026-12-29T12:06:00Z"
                ? {
                    ...row,
                    comment_count: p3Comments,
                    detail: { ...row.detail, comments_count: p3Comments },
                  }
                : row,
            );
            return makeResponse(200, {
              is_repo: true,
              generation: `p3-updates-${p3Comments}`,
              window: "30d",
              scope: "default",
              grouped: true,
              anchored_now: 1798546800,
              rows,
              sources: [],
              counts_by_kind: {},
              raw_counts_by_kind: {},
            });
          }
          if (u.startsWith("/api/git/pulse")) {
            return makeResponse(200, {
              is_repo: true,
              generation: "p3-pulse",
              scope: "default",
              window: "all",
              default_branch: "main",
              progress: { state: "ready", commits_scanned: 10, truncated: false },
              totals: {
                commits_default: 10,
                commits_all: 10,
                branches: 2,
                tags: 1,
                contributors_total: 2,
              },
              timeframe: {
                first_commit_at: "2026-11-01T00:00:00Z",
                last_commit_at: "2026-12-29T12:00:00Z",
              },
              cadence: { unit: "week", buckets: [] },
              active_branches: [],
              top_contributors: [],
            });
          }
          return makeResponse(200, {
            state: "current",
            revision: "p3-meta",
            refreshing: false,
            repository: { type: "repository", id: "root", standing: {} },
          });
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });

      const p3Mb = Object.assign(Object.create(mb), {
        objects: p3Store,
        navigation: {
          ...mb.navigation,
          openRoute: (href) => {
            p3NavCalls.push(href);
            return true;
          },
        },
      });
      const p3Host = p3Doc.createElement("div");
      const p3Handle = pulseMod.mountRepoRecentActivityPanel(
        p3Host,
        { path: "" },
        { root: true, isGithub: true },
        p3Mb,
        {},
      );
      await waitUntil(
        () => p3Host.querySelectorAll(".repo-pulse-activity-row").length === 4,
        "Recent Activity 4 high-signal rows",
      );

      const rowsBefore = p3Host.querySelectorAll(".repo-pulse-activity-row");
      const renderedRows = rowsBefore.map((row) => {
        const icon = row.querySelector(".repo-pulse-activity-icon");
        const badge = row.querySelector(".pulse-digest-verb-badge");
        const refEl = row.querySelector(".pulse-digest-entity-ref");
        const titleEl = row.querySelector(".repo-pulse-activity-title");
        const leadRef = row
          .querySelector(".pulse-digest-lead-ref")
          ?.querySelector(".git-ref-label");
        const trailRef = row
          .querySelector(".pulse-digest-trail-ref")
          ?.querySelector(".git-ref-label");
        const commentEl = row.querySelector(".pulse-digest-comment-tally");
        const commentNum = row.querySelector(".pulse-digest-comment-tally-num");
        const actorWrap = row.querySelector(".repo-pulse-activity-actor");
        const actorIdentity = actorWrap?.querySelector(".actor-identity");
        const actorAvatarBox = actorIdentity?.querySelector(".actor-avatar");
        return {
          href: row.getAttribute("href"),
          iconClass: icon?.className ?? "",
          iconHasCheckmark:
            (icon?.innerHTML ?? "") === mb.pulseGlyph("gitMerge") &&
            (icon?.innerHTML ?? "").includes("m15 6.5 2 2 4-4"),
          badgeText: badge?.textContent ?? "",
          badgeClass: badge?.className ?? "",
          entityRef: refEl && !refEl.hidden ? refEl.textContent : null,
          title: titleEl?.textContent ?? "",
          leadRef: leadRef?.textContent ?? null,
          trailRef: trailRef?.textContent ?? null,
          actorIconOnly: Boolean(
            actorIdentity?.classList.contains("actor-identity-icon-only") &&
              actorIdentity.querySelector(".actor-name") === null &&
              (actorWrap?.textContent ?? "") === "",
          ),
          actorAriaLabel: actorIdentity?.getAttribute("aria-label") ?? null,
          actorTip: actorIdentity?.getAttribute("data-tip-text") ?? null,
          actorHasAvatarImg: Boolean(actorAvatarBox?.querySelector("img")),
          actorHasFallbackGlyph: Boolean(
            actorAvatarBox &&
              !actorAvatarBox.querySelector("img") &&
              (actorAvatarBox.innerHTML ?? "").includes("<svg"),
          ),
          commentVisible: Boolean(commentEl && !commentEl.hidden),
          commentText: commentEl && !commentEl.hidden ? (commentNum?.textContent ?? "") : null,
          commentTip:
            commentEl && !commentEl.hidden ? commentEl.getAttribute("data-tip-text") : null,
        };
      });

      const pr42CommentEl = rowsBefore[1].querySelector(".pulse-digest-comment-tally");
      // Overview Recent Activity keeps `[Actor] [Age] [💬 N] [#N]` order (`mb-2zu1`).
      const pr42RowKids = rowsBefore[1].children;
      const actorPos = pr42RowKids.findIndex((el) =>
        el.classList?.contains("pulse-digest-activity-actor"),
      );
      const agePos = pr42RowKids.findIndex((el) => el.classList?.contains("pulse-digest-age"));
      const commentPos = pr42RowKids.findIndex((el) =>
        el.classList?.contains("pulse-digest-comment-tally"),
      );
      const entityPos = pr42RowKids.findIndex((el) =>
        el.classList?.contains("pulse-digest-entity-ref"),
      );
      assert.ok(
        actorPos >= 0 && agePos > actorPos && commentPos > agePos && entityPos > commentPos,
        `expected [Actor] -> [Age] -> [💬 N] -> [#N] in Recent Activity row (got ${actorPos}, ${agePos}, ${commentPos}, ${entityPos})`,
      );
      let defaultPrevented = false;
      let propagationStopped = false;
      pr42CommentEl.dispatchEvent({
        type: "click",
        button: 0,
        defaultPrevented: false,
        preventDefault() {
          defaultPrevented = true;
          this.defaultPrevented = true;
        },
        stopPropagation() {
          propagationStopped = true;
        },
      });

      const pr42ImgBefore = rowsBefore[1]
        .querySelector(".repo-pulse-activity-actor")
        ?.querySelector("img");
      assert.ok(pr42ImgBefore, "expected avatar <img> on merged pull request Overview row");
      p3Comments = 5;
      await p3Handle.refresh();
      await waitUntil(
        () =>
          p3Host
            .querySelectorAll(".repo-pulse-activity-row")[1]
            ?.querySelector(".pulse-digest-comment-tally-num")?.textContent === "5",
        "merged pull request comment count update 4 -> 5",
      );
      const pr42ImgAfter = p3Host
        .querySelectorAll(".repo-pulse-activity-row")[1]
        .querySelector(".repo-pulse-activity-actor")
        ?.querySelector("img");
      const pr42AvatarPreserved = pr42ImgAfter === pr42ImgBefore;
      assert.equal(
        pr42AvatarPreserved,
        true,
        "Recent Activity avatar <img> was recreated on repaint",
      );

      p3Handle.dispose();
      process.stdout.write(
        `${JSON.stringify(
          {
            tier1Selection,
            sparseSelection,
            localGitMixedSelection,
            branchOnlyFallback,
            renderedRows,
            commentClick: {
              defaultPrevented,
              propagationStopped,
              navCalls: p3NavCalls,
            },
            pr42AvatarPreserved,
          },
          null,
          2,
        )}\n`,
      );
      return;
    } finally {
      globalThis.document = prevDoc;
    }
  }
  assert.equal(PART, "steps", `unknown part ${PART}`);

  const vh = sandbox.MetabrowserViewHeader;
  const storeApi = sandbox.MetabrowserObjectStore;
  const mb = sandbox.metabrowser;
  const steps = [];

  // ── Step 1: Root view-header standing model & compact count formatting ────
  {
    const githubCtx = {
      provider: "github",
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
    };
    const subCtx = { ...githubCtx, served_prefix: "packages/sub" };
    const compactSamples = [0, 42, 999, 1000, 12400, 1250000].map((n) => [
      n,
      vh.formatCompactCount(n, mb.formatInteger),
    ]);

    const fullSnapshot = {
      state: "current",
      revision: "rev-1",
      refreshing: false,
      repository: {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "octo/demo",
        updated_at: "2026-09-16T18:00:00Z",
        url: "https://github.com/octo/demo",
        standing: {
          stars: 12400,
          forks: 342,
          watchers: 1050,
          visibility: "public",
          is_private: false,
          is_archived: true,
          is_template: true,
          is_fork: true,
          parent: { name: "upstream/demo", url: "https://github.com/upstream/demo" },
          license: { spdx_id: "MIT", name: "MIT License" },
          default_branch_ci_state: "SUCCESS",
          latest_release: {
            type: "release",
            id: "RE_1",
            tag_name: "v1.2.0",
            title: "Demo 1.2.0",
            published_at: "2026-09-16T15:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.2.0",
            is_prerelease: false,
          },
          releases_total: 2,
        },
      },
    };
    const readyDesc = vh.describeRepoStanding(fullSnapshot, githubCtx, {
      formatInteger: mb.formatInteger,
      licensePath: "LICENSE",
    });

    // Unsafe URLs stripped, NOASSERTION ignored, CI failure/pending tones mapped accurately.
    const unsafeAndFailure = vh.describeRepoStanding(
      {
        state: "current",
        repository: {
          standing: {
            stars: 1,
            forks: 0,
            watchers: 2,
            visibility: "private",
            is_private: true,
            is_archived: false,
            is_template: false,
            is_fork: true,
            parent: { name: "bad/origin", url: "javascript:alert(1)" },
            license: { spdx_id: "NOASSERTION", name: "Custom License" },
            default_branch_ci_state: "FAILURE",
            latest_release: {
              tag_name: "v0.9.0",
              url: "data:text/html,evil",
            },
          },
        },
      },
      githubCtx,
      { formatInteger: mb.formatInteger },
    );

    // Absence alone is never work on its way: only the caller's in-flight answer is.
    const absentEnvelope = {
      state: "absent",
      reason: "not_cached",
      refreshing: false,
      last_refresh: null,
      hold: null,
      repository: null,
    };
    const pendingCold = vh.describeRepoStanding(absentEnvelope, githubCtx, { inFlight: true });
    const absentIdle = vh.describeRepoStanding(absentEnvelope, githubCtx);
    const absentHeld = vh.describeRepoStanding(
      { ...absentEnvelope, hold: { reason: "budget_floor", retry_at: "2026-12-20T16:00:00Z" } },
      githubCtx,
    );
    const quietSignedOut = vh.describeRepoStanding(
      {
        state: "absent",
        reason: "not_logged_in",
        refreshing: false,
        last_refresh: {
          outcome: "not_logged_in",
          message: "not logged in",
          reset_at: null,
          at: "2024-12-28T09:00:00Z",
        },
        repository: null,
      },
      githubCtx,
    );
    const hiddenLocal = vh.describeRepoStanding(null, null);

    const renderedHtml = vh.renderRepoStandingHtml(readyDesc, {
      pulseGlyph: mb.pulseGlyph,
      ageLabelHtml: mb.ageLabelHtml,
      countPartsHtml: sandbox.MetabrowserFormatters.countPartsHtml,
    });

    steps.push({
      step: "root header describeRepoStanding and compact counts",
      githubRootCheck: {
        root: vh.isGithubRepoRoot(githubCtx),
        subfolder: vh.isGithubRepoRoot(subCtx),
        none: vh.isGithubRepoRoot(null),
      },
      compactSamples,
      ready: {
        mode: readyDesc.mode,
        badges: readyDesc.badges.map((b) => `${b.label}:${b.tone}`),
        forkParent: readyDesc.forkParent,
        counters: readyDesc.counters.map((c) => ({
          key: c.key,
          display: c.display,
          label: c.label,
          tooltip: c.tooltip,
        })),
        license: readyDesc.license,
      },
      unsafeAndFailure: {
        forkUrl: unsafeAndFailure.forkParent?.url,
        licenseLabel: unsafeAndFailure.license?.label,
        licenseSpdx: unsafeAndFailure.license?.spdxId,
        singularStar: unsafeAndFailure.counters[0]?.label,
      },
      provisionalModes: {
        pendingCold: pendingCold.mode,
        pendingCounters: pendingCold.counters.length,
        absentIdle: absentIdle.mode,
        absentHeld: absentHeld.mode,
        quietSignedOut: quietSignedOut.mode,
        quietCounters: quietSignedOut.counters.length,
        hiddenLocal: hiddenLocal.mode,
      },
      renderedContainsSvgAndSummaryNumber:
        renderedHtml.includes("<svg") &&
        renderedHtml.includes("summary-number") &&
        renderedHtml.includes("12.4k") &&
        renderedHtml.includes("MIT") &&
        !renderedHtml.includes("v1.2.0") &&
        !renderedHtml.includes("Passing"),
    });
  }

  // ── Step 2: Deterministic panel ordering & pure describeRepoPulse ─────────
  {
    const ordered = [
      { id: "folder.readme", placement: "content" },
      { id: "folder.file-overview", placement: "summary" },
      { id: "repo.recent-activity", placement: "summary", order: -5 },
      { id: "repo.pulse", placement: "summary", order: -10 },
    ]
      .sort(registryMod.comparePanels)
      .map((p) => p.id);

    let rejectedOrder = false;
    try {
      registryMod.validatePanelSpec({
        label: "Bad",
        placement: "summary",
        presentation: "surface",
        order: Number.NaN,
        resolve: () => null,
        mount: () => {},
      });
    } catch (err) {
      rejectedOrder = err instanceof TypeError;
    }

    const pulseData = {
      is_repo: true,
      generation: "gen-1",
      scope: "default",
      window: "all",
      default_branch: "main",
      served_ref: "main",
      shallow: true,
      shallow_since: "2024-06-01T00:00:00Z",
      progress: { state: "ready", commits_scanned: 14, truncated: false },
      totals: {
        commits_default: 10,
        commits_all: 14,
        commits_window: 10,
        non_merge_window: 9,
        branches: 3,
        tags: 2,
        contributors_total: 7,
        contributors_window: 7,
      },
      timeframe: {
        first_commit_at: "2024-11-15T10:00:00Z",
        last_commit_at: "2024-12-28T09:00:00Z",
      },
      latest_commit: {
        type: "commit",
        id: "abcdef1234567890abcdef1234567890abcdef12",
        href: "/commit/abcdef1234567890abcdef1234567890abcdef12",
        title: "add pulse panel",
        updated_at: "2024-12-28T09:00:00Z",
        actor: {
          name: "Alice",
          login: "alice",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
        },
      },
      cadence: {
        unit: "week",
        buckets: [
          { start: "2024-11-11T00:00:00Z", end: "2024-11-18T00:00:00Z", commits: 4, authors: 2 },
          { start: "2024-11-18T00:00:00Z", end: "2024-11-25T00:00:00Z", commits: 0, authors: 0 },
          { start: "2024-12-23T00:00:00Z", end: "2024-12-30T00:00:00Z", commits: 6, authors: 3 },
        ],
      },
      active_branches: [
        {
          name: "main",
          oid: "abcdef1234567890abcdef1234567890abcdef12",
          updated_at: "2024-12-28T09:00:00Z",
          is_default: true,
        },
        {
          name: "feature",
          oid: "1111111234567890abcdef1234567890abcdef12",
          updated_at: "2024-12-20T15:00:00Z",
          is_default: false,
        },
      ],
      top_contributors: Array.from({ length: 7 }, (_, i) => ({
        type: "contributor",
        id: `git:user-${i + 1}`,
        href: `/view/#contributor=git:user-${i + 1}`,
        title: `User ${i + 1}`,
        updated_at: "2024-12-28T09:00:00Z",
        actor: {
          name: `User ${i + 1}`,
          login: null,
          avatar_url: i === 0 ? "https://avatars.githubusercontent.com/u/1?s=40" : null,
          is_bot: false,
        },
        commits: 10 - i,
        share: (10 - i) / 50,
        last_commit_at: "2024-12-28T09:00:00Z",
      })),
    };

    const rootFiles = [
      "README.md",
      "LICENSE",
      "CONTRIBUTING.md",
      "SECURITY.md",
      "CODE_OF_CONDUCT.md",
      "src/app.py",
    ];
    const localDesc = pulseMod.describeRepoPulse(pulseData, null, null, {
      isGithub: false,
      rootFiles,
      formatInteger: mb.formatInteger,
    });

    const githubMeta = {
      state: "current",
      revision: "meta-rev-1",
      refreshing: false,
      source: "https://github.com/octo/demo",
      repository: {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "octo/demo",
        url: "https://github.com/octo/demo",
        standing: {
          stars: 42,
          forks: 7,
          watchers: 12,
          visibility: "public",
          is_private: false,
          is_archived: false,
          is_template: false,
          is_fork: false,
          description: "Fast offline-first repository browser.",
          homepage_url: "https://example.com/demo",
          topics: ["git", "python"],
          open_issues: 5,
          open_pull_requests: 2,
          releases_total: 3,
          latest_release: {
            type: "release",
            id: "RE_2",
            tag_name: "v1.2.0",
            title: "Demo 1.2.0",
            published_at: "2024-12-27T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.2.0",
            is_prerelease: false,
          },
        },
      },
    };
    const pullsSnap = {
      openCount: 2,
      rows: [
        {
          type: "pull-request",
          id: "41",
          href: "/pull/41",
          title: "Improve sparkline hover",
          updated_at: "2024-12-29T08:00:00Z",
          actor: { login: "bob", name: "Bob" },
        },
      ],
    };
    const githubDesc = pulseMod.describeRepoPulse(pulseData, githubMeta, pullsSnap, {
      isGithub: true,
      rootFiles,
      formatInteger: mb.formatInteger,
    });

    const failedMetaDesc = pulseMod.describeRepoPulse(
      pulseData,
      {
        state: "absent",
        reason: "network_error",
        refreshing: false,
        last_refresh: {
          outcome: "network_error",
          message: "Network offline",
          reset_at: null,
          at: "2024-12-28T09:00:00Z",
        },
      },
      null,
      { isGithub: true, formatInteger: mb.formatInteger },
    );
    const failedMetaEmptyDesc = pulseMod.describeRepoPulse(
      null,
      {
        state: "absent",
        reason: "network_error",
        refreshing: false,
        last_refresh: {
          outcome: "network_error",
          message: "Network offline",
          reset_at: null,
          at: "2024-12-28T09:00:00Z",
        },
      },
      null,
      { isGithub: true, formatInteger: mb.formatInteger },
    );
    const signedOutMetaDesc = pulseMod.describeRepoPulse(
      pulseData,
      {
        state: "absent",
        reason: "not_logged_in",
        refreshing: false,
        last_refresh: {
          outcome: "not_logged_in",
          message: "not logged in",
          reset_at: null,
          at: "2024-12-28T09:00:00Z",
        },
      },
      null,
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    // Saved data a newer Metabrowser wrote: the notice offers the page's one reset, whose
    // press every surface hears, over the metadata the record still holds.
    const newerCacheMetaDesc = pulseMod.describeRepoPulse(
      pulseData,
      {
        ...githubMeta,
        state: "stale",
        reason: "newer_cache",
        refreshing: false,
        last_refresh: {
          outcome: "newer_cache",
          message: "catalog schema 9 is newer than this build",
          reset_at: null,
          at: "2024-12-28T09:00:00Z",
        },
      },
      null,
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    const githubMultiReleaseDesc = pulseMod.describeRepoPulse(
      pulseData,
      {
        ...githubMeta,
        releases_total: 8,
        releases: [
          {
            type: "release",
            id: "RE_draft",
            tag_name: "v1.3.0-draft",
            title: "Draft 1.3.0",
            published_at: "2024-12-28T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.3.0-draft",
            is_prerelease: false,
            is_draft: true,
          },
          {
            type: "release",
            id: "RE_6",
            tag_name: "v1.2.0",
            title: "Demo 1.2.0",
            published_at: "2024-12-27T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.2.0",
            is_prerelease: false,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_dup",
            tag_name: "v1.2.0",
            title: "Duplicate 1.2.0",
            published_at: "2024-12-26T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.2.0",
            is_prerelease: false,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_5",
            tag_name: "v1.1.0",
            title: "Demo 1.1.0",
            published_at: "2024-12-20T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.1.0",
            is_prerelease: false,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_4",
            tag_name: "v1.0.0",
            title: "v1.0.0",
            published_at: "2024-12-10T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.0.0",
            is_prerelease: false,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_3",
            tag_name: "v0.9.0-rc.1",
            title: "Release Candidate 1",
            published_at: "2024-12-01T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v0.9.0-rc.1",
            is_prerelease: true,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_2",
            tag_name: "v0.8.0",
            title: "Demo 0.8.0",
            published_at: "2024-11-20T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v0.8.0",
            is_prerelease: false,
            is_draft: false,
          },
          {
            type: "release",
            id: "RE_1",
            tag_name: "v0.7.0",
            title: "Demo 0.7.0",
            published_at: "2024-11-01T12:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v0.7.0",
            is_prerelease: false,
            is_draft: false,
          },
        ],
      },
      pullsSnap,
      { isGithub: true, rootFiles, formatInteger: mb.formatInteger },
    );

    steps.push({
      step: "panel order and pure describeRepoPulse (local Git vs GitHub)",
      ordered,
      rejectedOrder,
      timeframeSample: pulseMod.formatTimeframe("2024-11-15T10:00:00Z", "2024-12-28T09:00:00Z"),
      communityFiles: pulseMod.detectCommunityFiles(rootFiles).map((f) => [f.label, f.href]),
      local: {
        state: localDesc.state,
        commitsDefault: localDesc.history.commitsDefault,
        commitsAll: localDesc.history.commitsAll,
        showAllCommits: localDesc.history.showAllCommits,
        shallowSince: localDesc.history.shallowSince,
        counts: localDesc.counts.map((c) => `${c.kind}:${c.count}`),
        cadenceHeights: localDesc.cadence.buckets.map((b) => b.heightPct),
        cadenceFirstTip: localDesc.cadence.buckets[0]?.tooltip,
        contributorCount: localDesc.topContributors.rows.length,
        contributorsTotal: localDesc.topContributors.total,
        recentKinds: localDesc.recentActivity.rows.map((r) => `${r.kind}:${r.title}`),
        metadataNotice: localDesc.metadataStatus.showNotice,
      },
      github: {
        description: githubDesc.about.description,
        homepage: githubDesc.about.homepage,
        topics: githubDesc.about.topics,
        hasRail: githubDesc.about.hasRail,
        fallbackRecentReleaseTags: githubDesc.about.recentReleases.map((r) => r.tagName),
        fallbackReleasesTotal: githubDesc.about.releasesTotal,
        multiRecentReleases: githubMultiReleaseDesc.about.recentReleases.map((r) => ({
          tagName: r.tagName,
          title: r.title,
          isPrerelease: r.isPrerelease,
          hasPublishedEpoch: r.publishedEpoch !== null,
        })),
        multiLatestMatchesFirst:
          githubMultiReleaseDesc.about.latestRelease?.tagName ===
          githubMultiReleaseDesc.about.recentReleases[0]?.tagName,
        multiReleasesTotal: githubMultiReleaseDesc.about.releasesTotal,
        counts: githubDesc.counts.map((c) => `${c.kind}:${c.count}:${c.href ?? "none"}`),
        recentKinds: githubDesc.recentActivity.rows.map((r) => `${r.kind}:${r.href}`),
      },
      failureNotice: {
        showNotice: failedMetaDesc.metadataStatus.showNotice,
        level: failedMetaDesc.metadataStatus.health?.level ?? null,
        summary: failedMetaDesc.metadataStatus.health?.summary ?? null,
        withoutLocalShow: failedMetaEmptyDesc.metadataStatus.showNotice,
        withoutLocalAction: failedMetaEmptyDesc.metadataStatus.actionLabel,
      },
      signedOutNotice: signedOutMetaDesc.metadataStatus.showNotice,
      newerCacheNotice: {
        showNotice: newerCacheMetaDesc.metadataStatus.showNotice,
        severity: newerCacheMetaDesc.metadataStatus.severity,
        actionKind: newerCacheMetaDesc.metadataStatus.actionKind,
        actionLabel: newerCacheMetaDesc.metadataStatus.actionLabel,
        noticeText: newerCacheMetaDesc.metadataStatus.noticeText,
        description: newerCacheMetaDesc.about.description,
      },
    });
  }

  // ── Step 3: Live shared projections, polling, idempotency, image preservation, pin switch, plain folder ──
  {
    const requests = [];
    let pulsePollIndex = 0;
    const pulseResponses = [
      {
        is_repo: true,
        generation: "g-index",
        scope: "default",
        window: "all",
        default_branch: "main",
        progress: { state: "indexing", commits_scanned: 2, truncated: false },
        totals: { commits_default: 0, commits_all: 0, branches: 1, tags: 0, contributors_total: 0 },
        cadence: { unit: "week", buckets: [] },
        active_branches: [],
        top_contributors: [],
      },
      {
        is_repo: true,
        generation: "g-ready-1",
        scope: "default",
        window: "all",
        default_branch: "main",
        progress: { state: "ready", commits_scanned: 10, truncated: false },
        totals: {
          commits_default: 10,
          commits_all: 10,
          branches: 2,
          tags: 1,
          contributors_total: 1,
        },
        timeframe: {
          first_commit_at: "2024-11-15T10:00:00Z",
          last_commit_at: "2024-12-28T09:00:00Z",
        },
        latest_commit: {
          type: "commit",
          id: "1111111111111111111111111111111111111111",
          href: "/commit/1111111111111111111111111111111111111111",
          title: "first ready commit",
          updated_at: "2024-12-28T09:00:00Z",
          actor: {
            name: "Alice",
            login: "alice",
            avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          },
        },
        cadence: {
          unit: "week",
          buckets: [
            { start: "2024-12-23T00:00:00Z", end: "2024-12-30T00:00:00Z", commits: 10, authors: 1 },
          ],
        },
        active_branches: [],
        top_contributors: [
          {
            type: "contributor",
            id: "git:alice",
            href: "/view/#contributor=git:alice",
            title: "Alice",
            updated_at: "2024-12-28T09:00:00Z",
            actor: {
              name: "Alice",
              login: "alice",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
            commits: 10,
            share: 1.0,
            last_commit_at: "2024-12-28T09:00:00Z",
          },
        ],
      },
      {
        is_repo: true,
        generation: "g-ready-2",
        scope: "default",
        window: "all",
        default_branch: "main",
        progress: { state: "ready", commits_scanned: 11, truncated: false },
        totals: {
          commits_default: 11,
          commits_all: 11,
          branches: 2,
          tags: 1,
          contributors_total: 1,
        },
        timeframe: {
          first_commit_at: "2024-11-15T10:00:00Z",
          last_commit_at: "2024-12-29T09:00:00Z",
        },
        latest_commit: {
          type: "commit",
          id: "2222222222222222222222222222222222222222",
          href: "/commit/2222222222222222222222222222222222222222",
          title: "second ready commit",
          updated_at: "2024-12-29T09:00:00Z",
          actor: {
            name: "Alice",
            login: "alice",
            avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          },
        },
        cadence: {
          unit: "week",
          buckets: [
            { start: "2024-12-23T00:00:00Z", end: "2024-12-30T00:00:00Z", commits: 11, authors: 1 },
          ],
        },
        active_branches: [],
        top_contributors: [
          {
            type: "contributor",
            id: "git:alice",
            href: "/view/#contributor=git:alice",
            title: "Alice",
            updated_at: "2024-12-29T09:00:00Z",
            actor: {
              name: "Alice",
              login: "alice",
              avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
            },
            commits: 11,
            share: 1.0,
            last_commit_at: "2024-12-29T09:00:00Z",
          },
        ],
      },
    ];

    let metaGetCount = 0;
    let metaPostCount = 0;
    const metaReadyRev1 = {
      state: "current",
      reason: null,
      freshness: "current",
      revision: "sha-standing-1",
      refreshing: false,
      source: "https://github.com/octo/demo",
      repository: {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "octo/demo",
        updated_at: "2026-09-16T18:00:00Z",
        url: "https://github.com/octo/demo",
        standing: {
          stars: 12400,
          forks: 342,
          watchers: 98,
          visibility: "public",
          is_private: false,
          is_archived: false,
          is_template: false,
          is_fork: false,
          description: "Initial repo description.",
          homepage_url: "https://example.com/demo",
          license: { spdx_id: "MIT", name: "MIT License" },
          topics: ["git"],
          open_issues: 4,
          open_pull_requests: 2,
          default_branch_ci_state: "success",
          releases_total: 1,
          latest_release: {
            type: "release",
            id: "RE_1",
            href: "https://github.com/octo/demo/releases/tag/v1.0.0",
            title: "v1.0.0",
            tag_name: "v1.0.0",
            published_at: "2026-09-16T15:00:00Z",
            url: "https://github.com/octo/demo/releases/tag/v1.0.0",
          },
        },
      },
      releases: [],
      releases_total: 1,
    };
    const metaReadyRev2 = {
      ...metaReadyRev1,
      revision: "sha-standing-2",
      repository: {
        ...metaReadyRev1.repository,
        standing: {
          ...metaReadyRev1.repository.standing,
          stars: 12500,
        },
      },
    };

    let currentMetaPhase = "cold";
    const mockFetch = async (url, init = {}) => {
      const method = init.method ?? "GET";
      requests.push(`${method} ${url}`);
      if (url.startsWith("/api/git/pulse/commits")) {
        return makeResponse(200, {
          is_repo: true,
          generation: "pulse-ready-1",
          scope: "default",
          window: "all",
          progress: {
            state: "ready",
            commits_scanned: 10,
            truncated: false,
            covers_since: null,
            reason: null,
          },
          available: false,
          reason: "over_cap",
          total_commits: 250,
          cap: 200,
          commits: [],
        });
      }
      if (url.startsWith("/api/git/pulse")) {
        const body = pulseResponses[Math.min(pulsePollIndex, pulseResponses.length - 1)];
        pulsePollIndex += 1;
        return makeResponse(200, body);
      }
      if (url.startsWith("/api/updates")) {
        return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
      }
      if (url.startsWith("/api/plugin/github/contributors")) {
        return makeResponse(200, {
          state: "absent",
          reason: "not_logged_in",
          freshness: "absent",
          refreshing: false,
          last_refresh: null,
          attributions_by_oid: {},
          attributions_by_git_id: {},
          profiles: {},
          pulls_by_login: {},
          pulls_limited: false,
          recent_pulls: [],
        });
      }
      if (url === "/api/plugin/github/repo-metadata" && method === "GET") {
        metaGetCount += 1;
        if (currentMetaPhase === "cold") {
          return makeResponse(200, {
            state: "absent",
            reason: "not_cached",
            freshness: "absent",
            revision: null,
            refreshing: false,
            last_refresh: null,
            repository: null,
            releases: [],
            releases_total: null,
          });
        }
        if (currentMetaPhase === "refreshing") {
          currentMetaPhase = "rev1";
          return makeResponse(200, metaReadyRev1);
        }
        if (currentMetaPhase === "rev1") {
          return makeResponse(200, metaReadyRev1);
        }
        return makeResponse(200, metaReadyRev2);
      }
      if (url === "/api/plugin/github/repo-metadata-refresh" && method === "POST") {
        metaPostCount += 1;
        const body = init.body ? JSON.parse(init.body) : {};
        if (body.retry) {
          if (currentMetaPhase === "rev1" && metaPostCount === 2) {
            // Idempotent re-refresh returning identical revision first.
            return makeResponse(200, { refresh: "not_due", repo_metadata: metaReadyRev1 });
          }
          currentMetaPhase = "rev2";
          return makeResponse(200, { refresh: "not_due", repo_metadata: metaReadyRev2 });
        }
        currentMetaPhase = "refreshing";
        return makeResponse(202, {
          refresh: "started",
          repo_metadata: {
            state: "absent",
            reason: "not_cached",
            freshness: "absent",
            revision: null,
            refreshing: true,
            last_refresh: null,
            repository: null,
            releases: [],
            releases_total: null,
          },
          status_route: "/api/plugin/github/repo-metadata",
        });
      }
      throw new Error(`Unexpected fetch ${method} ${url}`);
    };

    const isolatedStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(isolatedStore, {
      fetch: mockFetch,
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 10,
    });

    let repoNotifications = 0;
    const unsubRepo = isolatedStore.subscribe({ type: "repository", id: "root" }, () => {
      repoNotifications += 1;
    });

    // Mount BOTH root view-header standing AND Repository Pulse panel onto the SAME store.
    const standingEl = doc.createElement("div");
    standingEl.className = "view-header-standing page-header-line";
    standingEl.setAttribute("data-repo-standing", "");
    const standingHandle = storeApi.mountRepoStanding(standingEl, {
      store: isolatedStore,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: {
        snapshot: () => ({ complete: true, files: [{ path: "LICENSE", basename: "LICENSE" }] }),
        subscribe: () => () => {},
      },
    });

    const panelContainer = doc.createElement("div");
    const panelMb = Object.assign(Object.create(mb), {
      objects: isolatedStore,
      fileCatalog: {
        snapshot: () => ({
          complete: true,
          files: [
            { path: "LICENSE", basename: "LICENSE" },
            { path: "CONTRIBUTING.md", basename: "CONTRIBUTING.md" },
          ],
        }),
        subscribe: () => () => {},
      },
    });
    const panelHandle = pulseMod.mountRepoPulsePanel(
      panelContainer,
      { path: "" },
      { root: true, isGithub: true },
      panelMb,
      {},
    );
    const recentContainer = doc.createElement("div");
    const recentHandle = pulseMod.mountRepoRecentActivityPanel(
      recentContainer,
      { path: "" },
      { root: true, isGithub: true },
      panelMb,
      {},
    );

    const contributorImages = () =>
      panelContainer.querySelector(".repo-pulse-contributors-list")?.querySelectorAll("img") ?? [];
    const activityImages = () =>
      recentContainer.querySelector(".repo-recent-activity-list")?.querySelectorAll("img") ?? [];
    // The two polls finish independently. Sample the first revision once both
    // panels have painted their avatars and the header has its metadata.
    await waitUntil(
      () =>
        contributorImages().length > 0 &&
        activityImages().length > 0 &&
        standingEl.textContent.includes("12.4k"),
      "initial contributor and recent activity avatars and repository standing",
    );

    const standingTextBefore = standingEl.textContent;
    const contribImgsBefore = contributorImages();
    const activityImgsBefore = activityImages();
    assert.equal(contribImgsBefore.length, 1, "expected 1 contributor avatar image");
    assert.equal(activityImgsBefore.length, 1, "expected 1 recent activity avatar image");
    // Recent activity rows place the leading commit SHA before the title, rendered via titleNodes.
    const firstActivityRow = recentContainer.querySelector(".repo-pulse-activity-row");
    assert.ok(firstActivityRow, "expected at least one recent activity row");
    const shaNode = firstActivityRow.querySelector(".repo-pulse-activity-sha");
    const titleNode = firstActivityRow.querySelector(".repo-pulse-activity-title");
    assert.ok(shaNode && titleNode, "expected sha and title nodes inside recent activity row");
    assert.ok(
      firstActivityRow.children.indexOf(shaNode) < firstActivityRow.children.indexOf(titleNode),
      "leading .repo-pulse-activity-sha must precede .repo-pulse-activity-title",
    );
    const contribImgRefBefore = contribImgsBefore[0];
    const activityImgRefBefore = activityImgsBefore[0];
    const notificationsAtRev1 = repoNotifications;

    // Explicit refresh returning the SAME metadata revision: idempotent (0 new repo notifications!).
    await Promise.all([panelHandle.refresh(), recentHandle.refresh()]);
    await turn();
    const notificationsAfterSameRev = repoNotifications;

    // Second refresh returning rev2 (stars 12.5k) and pulse g-ready-2 (11 commits, same avatar URL):
    // updates text while preserving exact contributor avatar <img> DOM identity!
    await Promise.all([panelHandle.refresh(), recentHandle.refresh()]);
    await turn();
    const contribImgsAfter = contributorImages();
    const activityImgsAfter = activityImages();
    const avatarPreserved =
      contribImgsAfter.length === 1 &&
      contribImgsAfter[0] === contribImgRefBefore &&
      activityImgsAfter.length === 1 &&
      activityImgsAfter[0].getAttribute("src") === activityImgRefBefore.getAttribute("src");
    const standingTextAfter = standingEl.textContent;

    // Scope isolation: pin switch evicts revision-scoped contributor + invalidates git-pulse
    // (triggering one automatic re-fetch for the new revision), while retaining repository-scoped
    // repo-metadata without refetching it!
    const pulseRequestsBeforePin = pulsePollIndex;
    const metaGetsBeforePin = metaGetCount;
    isolatedStore.setScope({ revision: "rev-b" });
    const contributorEvictedAfterPin =
      isolatedStore.get({ type: "contributor", id: "git:alice" }) === undefined;
    await turn();
    const repoStillCachedAfterPin =
      isolatedStore.get({ type: "repository", id: "root" })?.standing?.stars ?? null;
    const pulseRefetchedAfterPin = pulsePollIndex === pulseRequestsBeforePin + 1;
    const metaNotRefetchedAfterPin = metaGetCount === metaGetsBeforePin;

    // Plain folder & subfolder resolve() returns null with ZERO requests for BOTH panels.
    const requestCountBeforePlain = requests.length;
    const panelSpec = pulseMod.createRepoPulsePanel(panelMb);
    const recentSpec = pulseMod.createRepoRecentActivityPanel(panelMb);
    const subfolderResolved = panelSpec.resolve({ path: "src" });
    const recentSubfolderResolved = recentSpec.resolve({ path: "src" });
    doc.setRootKind("folder");
    const plainFolderResolved = panelSpec.resolve({ path: "" });
    const recentPlainFolderResolved = recentSpec.resolve({ path: "" });
    const plainFolderExtraRequests = requests.length - requestCountBeforePlain;
    assert.equal(recentSubfolderResolved, null);
    assert.equal(recentPlainFolderResolved, null);

    unsubRepo();
    standingHandle.dispose();
    panelHandle.dispose();
    recentHandle.dispose();

    steps.push({
      step: "live shared projections, polling, idempotent repaint, image preservation, pin switch, plain folder",
      sharedNoDuplicatePost: metaPostCount === 3, // 1 auto + 2 explicit refreshes
      initialGetBeforeAutoPost:
        requests.indexOf("GET /api/plugin/github/repo-metadata") <
        requests.indexOf("POST /api/plugin/github/repo-metadata-refresh"),
      gitPulsePolledToReady: pulsePollIndex >= 2,
      idempotentSameRevisionDelta: notificationsAfterSameRev - notificationsAtRev1,
      standingContains124kBefore: standingTextBefore.includes("12.4k"),
      standingContains125kAfter: standingTextAfter.includes("12.5k"),
      avatarImgPreserved: avatarPreserved,
      repoStillCachedAfterPin,
      contributorEvictedAfterPin,
      pulseRefetchedAfterPin,
      metaNotRefetchedAfterPin,
      subfolderResolved,
      plainFolderResolved,
      plainFolderExtraRequests,
    });
  }

  // ── Step 4 (A1): 409 pin_changed is strictly bounded (no infinite retry loop) ──
  {
    const pinDoc = createMiniDocument("git");
    const pinListeners = new Map();
    let pinFetchCount = 0;
    const rawFetch = async (_url) => {
      pinFetchCount += 1;
      return {
        ok: false,
        status: 409,
        headers: new Headers({ "x-metabrowser-pin-changed": "sha-new" }),
        json: async () => ({ code: "pin_changed", error: "Another revision is served." }),
      };
    };
    const pinSandbox = createSdkSandbox({
      document: pinDoc,
      Headers,
      Request,
      Response,
      CustomEvent: class CustomEvent {
        constructor(type, init = {}) {
          this.type = type;
          this.detail = init.detail ?? null;
        }
      },
      location: { origin: "http://localhost", href: "http://localhost/view/", reload() {} },
      METABROWSER_SOURCE_PIN: { pin: "sha-old" },
      METABROWSER_REPOSITORY_CONTEXT: null,
      fetch: rawFetch,
      addEventListener(type, fn) {
        if (!pinListeners.has(type)) {
          pinListeners.set(type, new Set());
        }
        pinListeners.get(type).add(fn);
      },
      removeEventListener(type, fn) {
        pinListeners.get(type)?.delete(fn);
      },
      dispatchEvent(event) {
        for (const fn of [...(pinListeners.get(event.type) ?? [])]) {
          fn(event);
        }
        return true;
      },
    });
    // Load exact production source-pin-guard.js so window.fetch wraps rawFetch with guardFetch.
    vm.runInContext(fs.readFileSync(sourcePinGuardFile, "utf8"), pinSandbox, {
      filename: sourcePinGuardFile,
    });
    // Re-bind globalThis.window/document temporarily so repo-pulse-panel.js reads pinSandbox's guard.
    const prevWindow = globalThis.window;
    const prevDoc = globalThis.document;
    globalThis.window = pinSandbox;
    globalThis.document = pinDoc;
    try {
      const pinStore = pinSandbox.metabrowser.objects;
      let duplicateNotifications = 0;
      const pulseCheckHandle = pinStore.projection({
        name: "git-pulse",
        params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
      });
      const pinPanelContainer = pinDoc.createElement("div");
      const pinPanelHandle = pulseMod.mountRepoPulsePanel(
        pinPanelContainer,
        { path: "" },
        { root: true, isGithub: false },
        pinSandbox.metabrowser,
        {},
      );
      await new Promise((r) => setTimeout(r, 40));
      await turn();

      const requestsAfterInitial409 = pinFetchCount;
      const hasChangedFlag = pinSandbox.MetabrowserSourcePinGuard.hasChanged();
      const errorBox = pinPanelContainer.querySelector(".repo-pulse-error");
      const loadingBox = pinPanelContainer.querySelector(".repo-pulse-loading");
      const retryButtons = errorBox ? errorBox.querySelectorAll("button") : [];

      const unsubDup = pulseCheckHandle.subscribe(() => {
        duplicateNotifications += 1;
      });
      pinSandbox.dispatchEvent(
        new pinSandbox.CustomEvent("metabrowser:pin-changed", { detail: { pin: "sha-new" } }),
      );
      await turn();
      unsubDup();

      const requestsAfterDuplicateEvent = pinFetchCount;
      pinPanelHandle.dispose();
      pulseCheckHandle.release();

      steps.push({
        step: "A1: 409 pin_changed stops unbounded fetch loop and deduplicates pin-changed events",
        requestsAfterInitial409,
        requestsAfterDuplicateEvent,
        hasChangedFlag,
        renderedErrorWithoutLoading: Boolean(errorBox) && !loadingBox,
        errorHasRetryButton: retryButtons.length > 0,
        duplicatePinInvalidationNotifications: duplicateNotifications,
      });
    } finally {
      globalThis.window = prevWindow;
      globalThis.document = prevDoc;
    }
  }

  // ── Step 5 (A2): repo-metadata refresh() wakes immediately when cancelWork() runs mid-poll ──
  {
    let postNum = 0;
    let enteredSleep = null;
    const sleepEnteredPromise = new Promise((resolve) => {
      enteredSleep = resolve;
    });
    const sleepStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(sleepStore, {
      fetch: async (url, init = {}) => {
        const method = init.method ?? "GET";
        if (url.startsWith("/api/updates")) {
          return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
        }
        if (url.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            state: "absent",
            reason: "not_logged_in",
            freshness: "absent",
            refreshing: false,
            last_refresh: null,
            attributions_by_oid: {},
            attributions_by_git_id: {},
            profiles: {},
            pulls_by_login: {},
            pulls_limited: false,
            recent_pulls: [],
          });
        }
        if (url === "/api/plugin/github/repo-metadata" && method === "GET") {
          return makeResponse(200, {
            state: "current",
            revision: "rev-1",
            refreshing: false,
            repository: {
              type: "repository",
              id: "root",
              href: "/view/",
              title: "octo/demo",
              standing: { stars: 100, forks: 1, watchers: 1, visibility: "public" },
            },
            releases: [],
          });
        }
        if (url === "/api/plugin/github/repo-metadata-refresh" && method === "POST") {
          postNum += 1;
          if (postNum === 1) {
            return makeResponse(202, {
              refresh: "started",
              repo_metadata: {
                state: "current",
                revision: "rev-1",
                refreshing: true,
                repository: {
                  type: "repository",
                  id: "root",
                  href: "/view/",
                  title: "octo/demo",
                  standing: { stars: 100, forks: 1, watchers: 1, visibility: "public" },
                },
                releases: [],
              },
            });
          }
          return makeResponse(200, {
            refresh: "not_due",
            repo_metadata: {
              state: "current",
              revision: "rev-2",
              refreshing: false,
              repository: {
                type: "repository",
                id: "root",
                href: "/view/",
                title: "octo/demo",
                standing: { stars: 250, forks: 2, watchers: 3, visibility: "public" },
              },
              releases: [],
            },
          });
        }
        throw new Error(`Unexpected fetch ${method} ${url}`);
      },
      setTimeout: (fn, ms) => {
        if (ms >= 1000 && enteredSleep) {
          enteredSleep();
          enteredSleep = null;
        }
        return setTimeout(fn, ms);
      },
      clearTimeout,
      metadataPollIntervalMs: 5000,
      maxPolls: 5,
    });

    const h1 = sleepStore.projection({ name: "repo-metadata" });
    await turn();
    await turn();
    const firstRefresh = h1.refresh();
    await sleepEnteredPromise;
    // Navigate away while refresh() is mid-5000ms polling sleep.
    h1.release();
    const firstOutcome = await Promise.race([
      firstRefresh.then(
        () => "settled",
        () => "rejected",
      ),
      new Promise((resolve) => setTimeout(() => resolve("HUNG"), 150)),
    ]);

    // Re-acquire and trigger a second refresh(); must NOT hang on wedged proj.inFlight.
    const h2 = sleepStore.projection({ name: "repo-metadata" });
    const secondOutcome = await Promise.race([
      h2.refresh().then(
        () => "settled",
        () => "rejected",
      ),
      new Promise((resolve) => setTimeout(() => resolve("HUNG"), 150)),
    ]);
    const starsAfterSecondRefresh = h2.get()?.repository?.standing?.stars ?? null;
    const freshnessAfterSecondRefresh = h2.freshness();
    h2.release();

    steps.push({
      step: "A2: repo-metadata refresh() wakes on cancelWork() during poll sleep and next refresh succeeds",
      firstOutcome,
      secondOutcome,
      starsAfterSecondRefresh,
      freshnessAfterSecondRefresh,
    });
  }

  // ── Step 6 (A3): onIdle()/re-acquire resumes aborted reads, mid-poll indexing/refreshing, and aborted cold POST ──
  {
    const abortableWait = (signal) =>
      new Promise((_resolve, reject) => {
        const onAbort = () => reject(new DOMException("Aborted", "AbortError"));
        if (signal?.aborted) {
          onAbort();
          return;
        }
        signal?.addEventListener("abort", onAbort, { once: true });
      });

    // Sub-case 1: in-flight initial git-pulse read() aborted on idle -> never poisoned to "error", re-fetches on return.
    let sub1Calls = 0;
    const sub1Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(sub1Store, {
      fetch: async (_url, init = {}) => {
        sub1Calls += 1;
        if (sub1Calls === 1) {
          return abortableWait(init.signal);
        }
        return makeResponse(200, {
          is_repo: true,
          generation: "g-sub1",
          progress: { state: "ready", commits_scanned: 10, truncated: false },
          totals: {
            commits_default: 10,
            commits_all: 10,
            branches: 1,
            tags: 0,
            contributors_total: 1,
          },
          cadence: { unit: "week", buckets: [] },
          active_branches: [],
          top_contributors: [],
        });
      },
      gitPollIntervalMs: 5,
    });
    const sub1H1 = sub1Store.projection({ name: "git-pulse" });
    await turn();
    sub1H1.release();
    await turn();
    const sub1H2 = sub1Store.projection({ name: "git-pulse" });
    const sub1FreshnessOnReacquire = sub1H2.freshness();
    await new Promise((r) => setTimeout(r, 20));
    await turn();
    const sub1Settled = {
      calls: sub1Calls,
      freshnessOnReacquire: sub1FreshnessOnReacquire,
      freshnessAfterSettled: sub1H2.freshness(),
      commits: sub1H2.get()?.totals?.commits_default ?? null,
    };
    sub1H2.release();

    // Sub-case 2: mid-poll indexing (git-pulse) and refreshing (repo-metadata) canceled on idle -> resume on return.
    let sub2GitCalls = 0;
    let sub2MetaCalls = 0;
    const sub2Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(sub2Store, {
      fetch: async (url) => {
        if (url.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "pulse-ready-1",
            scope: "default",
            window: "all",
            progress: {
              state: "ready",
              commits_scanned: 10,
              truncated: false,
              covers_since: null,
              reason: null,
            },
            available: false,
            reason: "over_cap",
            total_commits: 250,
            cap: 200,
            commits: [],
          });
        }
        if (url.startsWith("/api/git/pulse")) {
          sub2GitCalls += 1;
          if (sub2GitCalls === 1) {
            return makeResponse(200, {
              is_repo: true,
              generation: "g-idx",
              progress: { state: "indexing", commits_scanned: 1, truncated: false },
              totals: {
                commits_default: 0,
                commits_all: 0,
                branches: 1,
                tags: 0,
                contributors_total: 0,
              },
              cadence: { unit: "week", buckets: [] },
              active_branches: [],
              top_contributors: [],
            });
          }
          return makeResponse(200, {
            is_repo: true,
            generation: "g-done",
            progress: { state: "ready", commits_scanned: 8, truncated: false },
            totals: {
              commits_default: 8,
              commits_all: 8,
              branches: 1,
              tags: 0,
              contributors_total: 1,
            },
            cadence: { unit: "week", buckets: [] },
            active_branches: [],
            top_contributors: [],
          });
        }
        if (url === "/api/plugin/github/repo-metadata") {
          sub2MetaCalls += 1;
          if (sub2MetaCalls === 1) {
            return makeResponse(200, {
              state: "absent",
              reason: "not_cached",
              refreshing: true,
              last_refresh: null,
              repository: null,
              releases: [],
            });
          }
          return makeResponse(200, {
            state: "current",
            revision: "meta-done",
            refreshing: false,
            repository: {
              type: "repository",
              id: "root",
              href: "/view/",
              title: "octo/demo",
              standing: { stars: 777, forks: 5, watchers: 9, visibility: "public" },
            },
            releases: [],
          });
        }
        throw new Error(`Unexpected fetch ${url}`);
      },
      gitPollIntervalMs: 15,
      metadataPollIntervalMs: 15,
    });
    const sub2Git1 = sub2Store.projection({ name: "git-pulse" });
    const sub2Meta1 = sub2Store.projection({ name: "repo-metadata" });
    await turn();
    await turn();
    // Release both before the 15ms poll fires.
    sub2Git1.release();
    sub2Meta1.release();
    await new Promise((r) => setTimeout(r, 35));
    const idlePollsWhileAway = { git: sub2GitCalls, meta: sub2MetaCalls };
    // Navigate back to /: onResume() restarts polling on both projections.
    const sub2Git2 = sub2Store.projection({ name: "git-pulse" });
    const sub2Meta2 = sub2Store.projection({ name: "repo-metadata" });
    await new Promise((r) => setTimeout(r, 50));
    await turn();
    const sub2Resumed = {
      idlePollsWhileAway,
      gitStateAfterReturn: sub2Git2.get()?.progress?.state ?? null,
      metaStarsAfterReturn: sub2Meta2.get()?.repository?.standing?.stars ?? null,
    };
    sub2Git2.release();
    sub2Meta2.release();

    // Sub-case 3: cold repo-metadata auto-POST aborted on idle -> resets autoRefreshAttempted and resumes on return.
    let sub3Posts = 0;
    const sub3Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(sub3Store, {
      fetch: async (url, init = {}) => {
        const method = init.method ?? "GET";
        if (url.startsWith("/api/updates")) {
          return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
        }
        if (url.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            state: "absent",
            reason: "not_logged_in",
            freshness: "absent",
            refreshing: false,
            last_refresh: null,
            attributions_by_oid: {},
            attributions_by_git_id: {},
            profiles: {},
            pulls_by_login: {},
            pulls_limited: false,
            recent_pulls: [],
          });
        }
        if (url === "/api/plugin/github/repo-metadata" && method === "GET") {
          return makeResponse(200, {
            state: "absent",
            reason: "not_cached",
            refreshing: false,
            last_refresh: null,
            repository: null,
            releases: [],
          });
        }
        if (url === "/api/plugin/github/repo-metadata-refresh" && method === "POST") {
          sub3Posts += 1;
          if (sub3Posts === 1) {
            return abortableWait(init.signal);
          }
          return makeResponse(200, {
            refresh: "not_due",
            repo_metadata: {
              state: "current",
              revision: "rev-cold-recovered",
              refreshing: false,
              repository: {
                type: "repository",
                id: "root",
                href: "/view/",
                title: "octo/demo",
                standing: { stars: 999, forks: 11, watchers: 22, visibility: "public" },
              },
              releases: [],
            },
          });
        }
        throw new Error(`Unexpected fetch ${method} ${url}`);
      },
      metadataPollIntervalMs: 10,
    });
    const sub3H1 = sub3Store.projection({ name: "repo-metadata" });
    await turn();
    await turn();
    // Navigate away while first cold POST is in flight.
    sub3H1.release();
    await turn();
    // Navigate back to /: onResume() re-fires cold POST and settles standing.
    const sub3H2 = sub3Store.projection({ name: "repo-metadata" });
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const sub3Recovered = {
      postAttempts: sub3Posts,
      starsAfterReturn: sub3H2.get()?.repository?.standing?.stars ?? null,
    };
    sub3H2.release();

    steps.push({
      step: "A3: onIdle()/re-acquire handles aborted read, mid-poll indexing/refreshing, and aborted cold POST",
      sub1Settled,
      sub2Resumed,
      sub3Recovered,
    });
  }

  // ── Step 7 (A4): HTTP 500 errors surface error/Retry on Repository Pulse and quiet fallback on standing ──
  {
    let failMode = true;
    const errStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(errStore, {
      fetch: async (url, init = {}) => {
        if (failMode) {
          return makeResponse(500, { error: "internal failure" });
        }
        const method = init.method ?? "GET";
        if (url.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "pulse-ready-1",
            scope: "default",
            window: "all",
            progress: {
              state: "ready",
              commits_scanned: 10,
              truncated: false,
              covers_since: null,
              reason: null,
            },
            available: false,
            reason: "over_cap",
            total_commits: 250,
            cap: 200,
            commits: [],
          });
        }
        if (url.startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "g-ok",
            default_branch: "main",
            progress: { state: "ready", commits_scanned: 4, truncated: false },
            totals: {
              commits_default: 4,
              commits_all: 4,
              branches: 1,
              tags: 0,
              contributors_total: 1,
            },
            cadence: { unit: "week", buckets: [] },
            active_branches: [],
            top_contributors: [],
          });
        }
        const okMeta = {
          state: "current",
          revision: "rev-ok",
          refreshing: false,
          repository: {
            type: "repository",
            id: "root",
            href: "/view/",
            title: "octo/demo",
            standing: { stars: 12400, forks: 10, watchers: 20, visibility: "public" },
          },
          releases: [],
        };
        if (method === "POST") {
          return makeResponse(200, { refresh: "not_due", repo_metadata: okMeta });
        }
        return makeResponse(200, okMeta);
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });

    const errDoc = createMiniDocument("git");
    const errStandingEl = errDoc.createElement("div");
    errStandingEl.className = "view-header-standing page-header-line";
    errStandingEl.setAttribute("data-repo-standing", "");
    const errStandingHandle = storeApi.mountRepoStanding(errStandingEl, {
      store: errStore,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });

    const errPanelEl = errDoc.createElement("div");
    const errPanelMb = Object.assign(Object.create(mb), {
      objects: errStore,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const errPanelHandle = pulseMod.mountRepoPulsePanel(
      errPanelEl,
      { path: "" },
      { root: true, isGithub: true },
      errPanelMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    const during500 = {
      standingMode: errStandingEl.getAttribute("data-standing-mode"),
      hasLoadingSkeleton: Boolean(errPanelEl.querySelector(".repo-pulse-loading")),
      hasPulseError: Boolean(errPanelEl.querySelector(".repo-pulse-error")),
      pulseRetryText:
        errPanelEl.querySelector(".repo-pulse-error")?.querySelector("button")?.textContent ?? null,
      hasMetaNotice: Boolean(errPanelEl.querySelector(".repo-pulse-notice")),
      metaRetryText:
        errPanelEl.querySelector(".repo-pulse-notice")?.querySelector("button")?.textContent ??
        null,
    };

    failMode = false;
    await errPanelHandle.refresh();
    await turn();
    const afterRecovery = {
      standingMode: errStandingEl.getAttribute("data-standing-mode"),
      standingHas124k: errStandingEl.textContent.includes("12.4k"),
      hasPulseError: Boolean(errPanelEl.querySelector(".repo-pulse-error")),
      hasMetaNotice: Boolean(errPanelEl.querySelector(".repo-pulse-notice")),
      hasCommitsBtn: Boolean(errPanelEl.querySelector(".repo-pulse-commits-btn")),
    };

    errStandingHandle.dispose();
    errPanelHandle.dispose();

    // Verify ambient GitHub network_error over healthy local Git Repo Summary stays quiet
    // inline (Tier 1) and reports `"offline"` via `mb.objects.registerHealthProvider`,
    // cleanly unregistering on `dispose()`.
    const tier1Providers = new Map();
    const tier1Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-tier1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(tier1Store, {
      fetch: async (url) => {
        const u = String(url);
        if (u.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "g-tier1",
            scope: "default",
            window: "all",
            progress: { state: "ready", commits_scanned: 4, truncated: false },
            available: false,
            reason: "over_cap",
            total_commits: 250,
            cap: 200,
            commits: [],
          });
        }
        if (u.startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "g-tier1",
            default_branch: "main",
            progress: { state: "ready", commits_scanned: 4, truncated: false },
            totals: {
              commits_default: 4,
              commits_all: 4,
              branches: 1,
              tags: 0,
              contributors_total: 1,
            },
            cadence: { unit: "week", buckets: [] },
            active_branches: [],
            top_contributors: [],
          });
        }
        if (u.startsWith("/api/plugin/github/repo-metadata")) {
          return makeResponse(200, {
            state: "absent",
            reason: "network_error",
            refreshing: false,
            last_refresh: {
              outcome: "network_error",
              message: "Network offline",
              reset_at: null,
              at: "2024-12-28T09:00:00Z",
            },
            repository: null,
            releases: [],
          });
        }
        return makeResponse(200, {
          state: "absent",
          reason: "not_cached",
          refreshing: false,
          last_refresh: null,
          attributions_by_oid: {},
          attributions_by_git_id: {},
          profiles: {},
          pulls_by_login: {},
          recent_pulls: [],
        });
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const tier1Objects = {
      ...tier1Store,
      registerHealthProvider(partId, fn) {
        tier1Providers.set(partId, fn);
        return () => {
          if (tier1Providers.get(partId) === fn) {
            tier1Providers.delete(partId);
          }
        };
      },
    };
    const tier1Doc = createMiniDocument("git");
    const tier1El = tier1Doc.createElement("div");
    const tier1Handle = pulseMod.mountRepoPulsePanel(
      tier1El,
      { path: "" },
      { root: true, isGithub: true },
      Object.assign(Object.create(mb), {
        objects: tier1Objects,
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      }),
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    assert.equal(Boolean(tier1El.querySelector(".repo-pulse-notice")), false);
    assert.equal(Boolean(tier1El.querySelector(".repo-pulse-commits-btn")), true);
    const tier1Snapshot = tier1Providers.get("folder.overview")?.() ?? null;
    assert.deepEqual(tier1Snapshot, {
      id: "folder.overview",
      level: "offline",
      summary: "Could not reach GitHub.",
      refreshing: false,
      reset_at: null,
      dependsOnRemote: true,
    });
    tier1Handle.dispose();
    assert.equal(tier1Providers.has("folder.overview"), false);

    steps.push({
      step: "A4: HTTP 500 surfaces error+Retry on Repository Pulse and quiet fallback on standing, recovering on retry",
      during500,
      afterRecovery,
    });
  }

  // ── Step 8 (A5, A6, A7, A9): topic cap, Treemap standing refresh coalescing, unsafe href / tally / openCount hygiene, contributor row replacement ──
  {
    // A7: protocol-relative href rejection, omitted Recent Activity tally, and no paginated openCount fallback.
    const unsafePulse = {
      is_repo: true,
      generation: "g-a7",
      default_branch: "main",
      progress: { state: "ready", commits_scanned: 3, truncated: false },
      totals: { commits_default: 3, commits_all: 3, branches: 1, tags: 0, contributors_total: 2 },
      latest_commit: {
        type: "commit",
        id: "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
        href: "//evil.example/commit",
        title: "safe title",
        updated_at: "2024-12-28T09:00:00Z",
      },
      cadence: { unit: "week", buckets: [] },
      active_branches: [],
      top_contributors: [
        {
          type: "contributor",
          id: "git:u1",
          href: "/\\evil.example/contrib",
          title: "User 1",
          actor: { name: "User 1", avatar_url: null },
          commits: 2,
          share: 0.67,
          last_commit_at: "2024-12-28T09:00:00Z",
        },
        {
          type: "contributor",
          id: "git:u2",
          href: "/view/#contributor=git:u2",
          title: "User 2",
          actor: { name: "User 2", avatar_url: "https://avatars.githubusercontent.com/u/2?s=40" },
          commits: 1,
          share: 0.33,
          last_commit_at: "2024-12-27T09:00:00Z",
        },
      ],
    };
    const a7Desc = pulseMod.describeRepoPulse(
      unsafePulse,
      null,
      {
        openCount: 50,
        rows: [
          {
            id: "1",
            title: "Bad protocol-relative PR",
            href: "//evil.example/pr/1",
            updated_at: "2024-12-29T00:00:00Z",
          },
          {
            id: "2",
            title: "Bad backslash PR",
            href: "/\\evil.example/pr/2",
            updated_at: "2024-12-29T00:00:00Z",
          },
          {
            id: "3",
            title: "Bad control char PR",
            href: "/pull/3\n",
            updated_at: "2024-12-29T00:00:00Z",
          },
          { id: "4", title: "Safe PR", href: "/pull/4", updated_at: "2024-12-29T00:00:00Z" },
        ],
      },
      { isGithub: true, formatInteger: mb.formatInteger },
    );

    // A5 + A6 + A9: 10-topic rail cap, root Treemap Refresh via refreshRepoStandings + coalescing, and avatar replacement order.
    let treemapPostCount = 0;
    let currentStars = 12400;
    let pulseVersion = 1;
    const manyTopics = Array.from({ length: 10 }, (_, i) => `topic-${i + 1}`);
    const a6Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(a6Store, {
      fetch: async (url, init = {}) => {
        const method = init.method ?? "GET";
        if (url.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "pulse-ready-1",
            scope: "default",
            window: "all",
            progress: {
              state: "ready",
              commits_scanned: 10,
              truncated: false,
              covers_since: null,
              reason: null,
            },
            available: false,
            reason: "over_cap",
            total_commits: 250,
            cap: 200,
            commits: [],
          });
        }
        if (url.startsWith("/api/git/pulse")) {
          const u1Avatar =
            pulseVersion >= 2 ? "https://avatars.githubusercontent.com/u/1?s=40" : null;
          return makeResponse(200, {
            ...unsafePulse,
            generation: `g-v${pulseVersion}`,
            top_contributors: [
              {
                ...unsafePulse.top_contributors[0],
                actor: { name: "User 1", avatar_url: u1Avatar },
              },
              unsafePulse.top_contributors[1],
            ],
          });
        }
        if (method === "POST") {
          treemapPostCount += 1;
          currentStars += 100;
          return makeResponse(200, {
            refresh: "not_due",
            repo_metadata: {
              state: "current",
              revision: `rev-stars-${currentStars}`,
              refreshing: false,
              repository: {
                type: "repository",
                id: "root",
                href: "/view/",
                title: "octo/demo",
                standing: {
                  stars: currentStars,
                  forks: 10,
                  watchers: 20,
                  visibility: "public",
                  topics: manyTopics,
                },
              },
              releases: [],
            },
          });
        }
        return makeResponse(200, {
          state: "current",
          revision: `rev-stars-${currentStars}`,
          refreshing: false,
          repository: {
            type: "repository",
            id: "root",
            href: "/view/",
            title: "octo/demo",
            standing: {
              stars: currentStars,
              forks: 10,
              watchers: 20,
              visibility: "public",
              topics: manyTopics,
            },
          },
          releases: [],
        });
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });

    const hostEl = doc.createElement("div");
    const treemapStandingEl = doc.createElement("div");
    treemapStandingEl.className = "view-header-standing page-header-line";
    treemapStandingEl.setAttribute("data-repo-standing", "");
    const treemapDescEl = doc.createElement("div");
    treemapDescEl.className = "view-header-description";
    treemapDescEl.setAttribute("data-repo-description", "");
    treemapDescEl.hidden = true;
    const treemapViewEl = doc.createElement("div");
    treemapViewEl.setAttribute("data-plugin-view", "treemap");
    treemapViewEl.setAttribute("data-active-view", "true");
    hostEl.append(treemapStandingEl, treemapDescEl, treemapViewEl);
    const treemapStandingHandle = storeApi.mountRepoStanding(treemapStandingEl, {
      store: a6Store,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    await turn();
    await turn();
    const standingBeforeTreemapRefresh = treemapStandingEl.textContent;

    // A6: Load production view-composition.js, mount ONLY Treemap (Overview unmounted),
    // and run real composition.refresh(hostEl, ...) as shell Refresh (1) does on root Treemap.
    sandbox.HTMLElement = Object;
    vm.runInContext(fs.readFileSync(viewCompositionFile, "utf8"), sandbox, {
      filename: viewCompositionFile,
    });
    const vc = sandbox.MetabrowserViewComposition;
    let treemapRefreshes = 0;
    const treemapRenderer = {
      render() {
        return {
          dispose() {},
          async refresh() {
            treemapRefreshes += 1;
            return true;
          },
        };
      },
    };
    const views = [{ renderer: treemapRenderer, view: { id: "treemap" } }];
    const disposers = [];
    const ctxRef = { current: { path: "" } };
    vc.retain(hostEl, { views, context: ctxRef }, disposers);
    await vc.mount(treemapViewEl, treemapRenderer, ctxRef.current, disposers);
    const vcRefreshOutcome = await vc.refresh(hostEl, views, { path: "" }, () => true);
    await turn();
    const standingAfterTreemapRefresh = treemapStandingEl.textContent;
    const postsAfterTreemapOnlyRefresh = treemapPostCount;

    // Mount Repository Pulse panel too: check A5 topic cap, A7 omitted Recent Activity tally, A6 coalescing, and A9 row replacement.
    const a5PanelEl = doc.createElement("div");
    const a5PanelMb = Object.assign(Object.create(mb), {
      objects: a6Store,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const a5PanelHandle = pulseMod.mountRepoPulsePanel(
      a5PanelEl,
      { path: "" },
      { root: true, isGithub: true },
      a5PanelMb,
      {},
    );
    await turn();
    await turn();

    const topicChips = treemapDescEl.querySelectorAll(".view-header-topic");
    const moreChip = treemapDescEl.querySelector(".view-header-topic-more");
    assert(
      a5PanelEl.querySelectorAll(".repo-pulse-topic, .view-header-topic").length === 0,
      "Pulse right rail must not render repository topic chips above Releases",
    );
    const subheadings = a5PanelEl.querySelectorAll(".repo-pulse-col-heading");
    const contributorsHeadingHasTally = (subheadings[0]?.innerHTML ?? "").includes("heading-tally");
    const activityHeadingHasTally = (subheadings[1]?.innerHTML ?? "").includes("heading-tally");

    // A9: Replace contributor #1's avatarUrl (null -> https) while keeping contributor #2's <img> node intact.
    const u2ImgBefore = a5PanelEl.querySelectorAll("img")[0];
    pulseVersion = 2;
    // A6 coalescing: refreshing standing via composition + panel concurrently issues at most 1 POST.
    await Promise.all([
      vc.refresh(hostEl, views, { path: "" }, () => true),
      a5PanelHandle.refresh(),
    ]);
    await turn();
    const postsAfterCoalescedRefresh = treemapPostCount;
    const contribRowsAfter = a5PanelEl.querySelectorAll(".repo-pulse-contributor-row");
    const imgsAfter = a5PanelEl.querySelectorAll("img");

    for (const d of disposers) {
      d();
    }
    a5PanelHandle.dispose();
    treemapStandingHandle.dispose();

    steps.push({
      step: "A5-A9: topic cap, Treemap standing refresh & coalescing, href/tally/openCount hygiene, row replacement",
      a7: {
        latestCommitFallbackHref: a7Desc.history.latestCommit?.href,
        contributorFallbackHref: a7Desc.topContributors.rows[0]?.href,
        safePullHrefsOnly: a7Desc.recentActivity.rows
          .filter((r) => r.kind === "pull")
          .map((r) => r.href),
        openPullsOmittedWithoutStanding: !a7Desc.counts.some((c) => c.kind === "pulls"),
        contributorsHeadingHasTally,
        activityHeadingHasTally,
      },
      a5: {
        totalTopicChipsRendered: topicChips.length,
        moreChipText: moreChip?.textContent ?? null,
        moreChipTip: moreChip?.getAttribute("data-tip-text") ?? null,
      },
      a6: {
        standingBefore124k: standingBeforeTreemapRefresh.includes("12.4k"),
        standingAfter125k: standingAfterTreemapRefresh.includes("12.5k"),
        vcRefreshOutcome,
        treemapRefreshes,
        postsAfterTreemapOnlyRefresh,
        coalescedAddedOnePost: postsAfterCoalescedRefresh === postsAfterTreemapOnlyRefresh + 1,
      },
      a9: {
        rowOrderIds: contribRowsAfter.map((r) => r.getAttribute("data-contributor-id")),
        secondContributorImgPreserved: imgsAfter.length === 2 && imgsAfter[1] === u2ImgBefore,
      },
    });
  }

  // ── Step 9 (B1 & B2): failed refresh on unsettled snapshots preserves Retry/quiet fallback + maxPolls fails cleanly ──
  {
    // B1 Path 1: cold GET returns absent/not_cached, auto-POST 500s -> clicking Retry while POST still 500s
    // leaves freshness="stale" with error set; standing must stay quiet and panel must keep Retry.
    // B1 Path 2: git-pulse read returns indexing, explicit refresh() 500s -> panel must show error+Retry (not skeleton).
    // B1 Path 3: repo-metadata refresh() POST returns 202 refreshing:true, poll GET 500s -> standing quiet & panel Retry.
    let metaStage = "cold_post_500";
    let gitStage = "indexing_then_500";
    const b1Calls = { git: 0, metaGet: 0, metaPost: 0 };
    const b1Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-b1", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(b1Store, {
      fetch: async (url, init) => {
        const u = String(url);
        const method = init?.method ?? "GET";
        if (u.startsWith("/api/git/pulse")) {
          b1Calls.git += 1;
          if (gitStage === "indexing_then_500") {
            gitStage = "fail_500";
            return makeResponse(200, {
              is_repo: true,
              progress: { state: "indexing", commits_scanned: 5, truncated: false },
            });
          }
          return makeResponse(500, { error: "git pulse boom" });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            state: "absent",
            reason: "not_logged_in",
            freshness: "absent",
            refreshing: false,
            last_refresh: null,
            attributions_by_oid: {},
            attributions_by_git_id: {},
            profiles: {},
            pulls_by_login: {},
            pulls_limited: false,
            recent_pulls: [],
          });
        }
        if (method === "POST") {
          b1Calls.metaPost += 1;
        } else {
          b1Calls.metaGet += 1;
        }
        if (metaStage === "cold_post_500") {
          if (method === "POST") {
            return makeResponse(500, { error: "post boom" });
          }
          return makeResponse(200, {
            state: "absent",
            reason: "not_cached",
            refreshing: false,
            last_refresh: null,
            repository: null,
            releases: [],
          });
        }
        if (metaStage === "poll_500") {
          if (method === "POST") {
            return makeResponse(202, {
              refresh: "started",
              repo_metadata: {
                state: "absent",
                reason: "not_cached",
                refreshing: true,
                last_refresh: null,
                repository: null,
                releases: [],
              },
            });
          }
          return makeResponse(500, { error: "poll get boom" });
        }
        return makeResponse(500, { error: "unexpected" });
      },
      gitPollIntervalMs: 1000,
      metadataPollIntervalMs: 5,
    });

    const b1Doc = createMiniDocument("git");
    const b1StandingEl = b1Doc.createElement("div");
    b1StandingEl.className = "view-header-standing page-header-line";
    b1StandingEl.setAttribute("data-repo-standing", "");
    const b1StandingHandle = storeApi.mountRepoStanding(b1StandingEl, {
      store: b1Store,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const b1PanelEl = b1Doc.createElement("div");
    const b1PanelMb = Object.assign(Object.create(mb), {
      objects: b1Store,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const b1PanelHandle = pulseMod.mountRepoPulsePanel(
      b1PanelEl,
      { path: "" },
      { root: true, isGithub: true },
      b1PanelMb,
      {},
    );
    const b1PulseProbe = b1Store.projection({
      name: "git-pulse",
      params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
    });
    const b1MetaProbe = b1Store.projection({ name: "repo-metadata" });
    await new Promise((r) => setTimeout(r, 30));
    await turn();

    // Trigger Retry while POST still returns 500 AND git-pulse refresh() returns 500 from indexing state.
    await b1PanelHandle.refresh();
    await turn();
    const afterRetryStill500 = {
      calls: { ...b1Calls },
      pulseFreshness: b1PulseProbe.freshness(),
      pulseErrorHas500: String(b1PulseProbe.error()?.message ?? "").includes("500"),
      metaFreshness: b1MetaProbe.freshness(),
      metaErrorHas500: String(b1MetaProbe.error()?.message ?? "").includes("500"),
      standingMode: b1StandingEl.getAttribute("data-standing-mode"),
      hasMetaNotice: Boolean(b1PanelEl.querySelector(".repo-pulse-notice")),
      metaRetryText:
        b1PanelEl.querySelector(".repo-pulse-notice")?.querySelector("button")?.textContent ?? null,
      hasLoadingSkeleton: Boolean(b1PanelEl.querySelector(".repo-pulse-loading")),
      hasPulseError: Boolean(b1PanelEl.querySelector(".repo-pulse-error")),
      pulseRetryText:
        b1PanelEl.querySelector(".repo-pulse-error")?.querySelector("button")?.textContent ?? null,
    };

    // Path 3: POST returns 202 refreshing:true, then refresh() poll GET 500s.
    metaStage = "poll_500";
    await b1PanelHandle.refresh();
    await turn();
    const afterRefreshPoll500 = {
      calls: { ...b1Calls },
      metaFreshness: b1MetaProbe.freshness(),
      metaErrorHas500: String(b1MetaProbe.error()?.message ?? "").includes("500"),
      standingMode: b1StandingEl.getAttribute("data-standing-mode"),
      hasMetaNotice: Boolean(b1PanelEl.querySelector(".repo-pulse-notice")),
      metaRetryText:
        b1PanelEl.querySelector(".repo-pulse-notice")?.querySelector("button")?.textContent ?? null,
    };

    b1PulseProbe.release();
    b1MetaProbe.release();
    b1StandingHandle.dispose();
    b1PanelHandle.dispose();

    // B2: maxPolls exhaustion calls controls.fail() on git-pulse and repo-metadata so Retry appears.
    const b2Calls = { git: 0, metaGet: 0, metaPost: 0 };
    const b2Store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-b2", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(b2Store, {
      fetch: async (url, init) => {
        const u = String(url);
        const method = init?.method ?? "GET";
        if (u.startsWith("/api/git/pulse")) {
          b2Calls.git += 1;
          return makeResponse(200, {
            is_repo: true,
            progress: { state: "indexing", commits_scanned: 1, truncated: false },
          });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            state: "absent",
            reason: "not_logged_in",
            freshness: "absent",
            refreshing: false,
            last_refresh: null,
            attributions_by_oid: {},
            attributions_by_git_id: {},
            profiles: {},
            pulls_by_login: {},
            pulls_limited: false,
            recent_pulls: [],
          });
        }
        if (method === "POST") {
          b2Calls.metaPost += 1;
        } else {
          b2Calls.metaGet += 1;
        }
        const refreshingEnv = {
          state: "absent",
          reason: "not_cached",
          refreshing: true,
          last_refresh: null,
          repository: null,
          releases: [],
        };
        if (method === "POST") {
          return makeResponse(202, { refresh: "started", repo_metadata: refreshingEnv });
        }
        return makeResponse(200, refreshingEnv);
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
      maxPolls: 2,
    });
    const b2Doc = createMiniDocument("git");
    const b2StandingEl = b2Doc.createElement("div");
    b2StandingEl.className = "view-header-standing page-header-line";
    b2StandingEl.setAttribute("data-repo-standing", "");
    const b2StandingHandle = storeApi.mountRepoStanding(b2StandingEl, {
      store: b2Store,
      repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const b2PanelEl = b2Doc.createElement("div");
    const b2PanelMb = Object.assign(Object.create(mb), {
      objects: b2Store,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const b2PanelHandle = pulseMod.mountRepoPulsePanel(
      b2PanelEl,
      { path: "" },
      { root: true, isGithub: true },
      b2PanelMb,
      {},
    );
    const b2PulseProbe = b2Store.projection({
      name: "git-pulse",
      params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
    });
    const b2MetaProbe = b2Store.projection({ name: "repo-metadata" });
    await new Promise((r) => setTimeout(r, 80));
    await turn();

    const afterMaxPolls = {
      calls: { ...b2Calls },
      pulseFreshness: b2PulseProbe.freshness(),
      pulseErrorTimedOut: String(b2PulseProbe.error()?.message ?? "").includes("timed out."),
      metaFreshness: b2MetaProbe.freshness(),
      metaErrorTimedOut: String(b2MetaProbe.error()?.message ?? "").includes("timed out."),
      standingMode: b2StandingEl.getAttribute("data-standing-mode"),
      hasLoadingSkeleton: Boolean(b2PanelEl.querySelector(".repo-pulse-loading")),
      hasPulseError: Boolean(b2PanelEl.querySelector(".repo-pulse-error")),
      pulseRetryText:
        b2PanelEl.querySelector(".repo-pulse-error")?.querySelector("button")?.textContent ?? null,
      hasMetaNotice: Boolean(b2PanelEl.querySelector(".repo-pulse-notice")),
      metaRetryText:
        b2PanelEl.querySelector(".repo-pulse-notice")?.querySelector("button")?.textContent ?? null,
    };

    // Explicit refresh() hitting maxPolls also rejects (freshness="stale", error="...timed out.") and keeps Retry visible.
    await b2MetaProbe.refresh().catch(() => {});
    await turn();
    const afterRefreshMaxPolls = {
      calls: { ...b2Calls },
      metaFreshness: b2MetaProbe.freshness(),
      metaErrorTimedOut: String(b2MetaProbe.error()?.message ?? "").includes("timed out."),
      standingMode: b2StandingEl.getAttribute("data-standing-mode"),
      hasMetaNotice: Boolean(b2PanelEl.querySelector(".repo-pulse-notice")),
      metaRetryText:
        b2PanelEl.querySelector(".repo-pulse-notice")?.querySelector("button")?.textContent ?? null,
    };

    b2PulseProbe.release();
    b2MetaProbe.release();
    b2StandingHandle.dispose();
    b2PanelHandle.dispose();

    steps.push({
      step: "B1-B2: failed refresh on unsettled snapshots preserves Retry/quiet fallback and maxPolls fails cleanly",
      afterRetryStill500,
      afterRefreshPoll500,
      afterMaxPolls,
      afterRefreshMaxPolls,
    });
  }

  // ── Step 7c: GET answering absent, then the automatic POST: loading never lapses ──
  // The first GET answers absent and the projection's read sends the automatic POST after
  // it; until that POST answers, every notification and the header must still read loading.
  // When the POST answers that GitHub is held, the header paints nothing and the panel says
  // why; when it answers with a job, loading stays until the job's data lands.
  {
    /**
     * @param {"held" | "job"} postAnswer
     */
    async function runInterleaving(postAnswer) {
      /** @type {(value?: unknown) => void} */
      let releasePost = () => {};
      const postGate = new Promise((resolve) => {
        releasePost = resolve;
      });
      const calls = { metaGet: 0, metaPost: 0 };
      const retryAt = "2026-12-20T16:00:00Z";
      const absent = {
        state: "absent",
        reason: "not_cached",
        refreshing: false,
        last_refresh: null,
        hold: null,
        repository: null,
        releases: [],
      };
      const ready = {
        state: "current",
        reason: null,
        refreshing: false,
        hold: null,
        last_refresh: { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
        repository: {
          type: "repository",
          id: "root",
          href: "/view/",
          title: "octo/demo",
          updated_at: "2026-12-20T15:00:00Z",
          standing: {
            stars: 3,
            forks: 1,
            open_issues: 0,
            releases_total: 0,
            description: "Fast local repository browser",
          },
        },
        releases: [],
      };
      const ivStore = storeApi.createObjectStore({
        getScope: () => ({ revision: `rev-iv-${postAnswer}`, repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(ivStore, {
        fetch: async (url, init) => {
          const u = String(url);
          const method = init?.method ?? "GET";
          if (u.startsWith("/api/git/pulse")) {
            return makeResponse(500, { error: "not under test" });
          }
          if (!u.startsWith("/api/plugin/github/repo-metadata")) {
            return makeResponse(500, { error: "not under test" });
          }
          if (method === "POST") {
            calls.metaPost += 1;
            await postGate;
            if (postAnswer === "held") {
              return makeResponse(200, {
                refresh: "not_due",
                repo_metadata: { ...absent, hold: { reason: "budget_floor", retry_at: retryAt } },
              });
            }
            return makeResponse(202, {
              refresh: "started",
              repo_metadata: { ...absent, refreshing: true },
            });
          }
          calls.metaGet += 1;
          return makeResponse(200, calls.metaPost > 0 && postAnswer === "job" ? ready : absent);
        },
        gitPollIntervalMs: 1000,
        metadataPollIntervalMs: 5,
      });
      const ivDoc = createMiniDocument("git");
      const headerEl = ivDoc.createElement("div");
      headerEl.className = "view-header";
      const standingEl = ivDoc.createElement("div");
      standingEl.className = "view-header-standing page-header-line";
      standingEl.setAttribute("data-repo-standing", "");
      const descEl = ivDoc.createElement("p");
      descEl.className = "view-header-description";
      descEl.setAttribute("data-repo-description", "");
      descEl.hidden = true;
      headerEl.append(standingEl, descEl);
      const standingHandle = storeApi.mountRepoStanding(standingEl, {
        store: ivStore,
        repoContext: sandbox.METABROWSER_REPOSITORY_CONTEXT,
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      });
      const panelEl = ivDoc.createElement("div");
      const panelMb = Object.assign(Object.create(mb), {
        objects: ivStore,
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      });
      const panelHandle = pulseMod.mountRepoPulsePanel(
        panelEl,
        { path: "" },
        { root: true, isGithub: true },
        panelMb,
        {},
      );
      const probe = ivStore.projection({ name: "repo-metadata" });
      /** @type {{work: string, standingMode: string | null, hasData: boolean, descriptionHidden: boolean}[]} */
      const seen = [];
      const record = () => {
        const snap = probe.get();
        seen.push({
          work: mb.refreshWork(probe).state,
          standingMode: standingEl.getAttribute("data-standing-mode"),
          hasData: Boolean(snap && typeof snap === "object" && snap.repository),
          descriptionHidden: descEl.hidden,
        });
      };
      const unsubscribe = probe.subscribe(record);
      await waitUntil(() => calls.metaPost === 1, `automatic POST sent (${postAnswer})`);
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      record();
      const beforePostAnswered = seen.splice(0);
      releasePost();
      await waitUntil(
        () =>
          postAnswer === "held"
            ? mb.refreshWork(probe).state === "held"
            : Boolean(probe.get()?.repository),
        `automatic POST answered (${postAnswer})`,
      );
      await new Promise((r) => setTimeout(r, 20));
      await turn();
      record();
      const notice = panelEl.querySelector(".repo-pulse-notice");
      const descTextEl = descEl.querySelector(".view-header-description-text");
      const afterPostAnswered = {
        work: mb.refreshWork(probe).state,
        standingMode: standingEl.getAttribute("data-standing-mode"),
        noticeText: notice?.textContent ?? null,
        noticeButton: notice?.querySelector("button")?.textContent ?? null,
        descriptionHidden: descEl.hidden,
        descriptionText: descTextEl ? descTextEl.textContent : descEl.textContent,
        descriptionTip:
          descTextEl?.getAttribute("data-tip-text") ?? descEl.getAttribute("data-tip-text"),
      };
      const seenAfter = seen.splice(0);
      unsubscribe();
      probe.release();
      standingHandle.dispose();
      panelHandle.dispose();
      return { calls, beforePostAnswered, seenAfter, afterPostAnswered };
    }

    const held = await runInterleaving("held");
    const job = await runInterleaving("job");
    steps.push({
      step: "Interleaving: GET absent then automatic POST keeps loading; a hold paints quiet and says why",
      held,
      job,
      heldNoticeExpected: mb.refreshHoldText({
        reason: "budget_floor",
        retry_at: "2026-12-20T16:00:00Z",
      }),
    });
  }

  // ── Step 8: Shared pulse-timeline-chart.js captions, bucket_step, responsive pickAxisTicks, Overview DOM ──
  {
    const mkIso = (epoch) => new Date(epoch * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
    const day0 = Date.UTC(2026, 11, 1, 0, 0, 0) / 1000; // 2026-12-01T00:00:00Z
    const hourBuckets24 = Array.from({ length: 24 }, (_, i) => ({
      start: mkIso(day0 + i * 3600),
      end: mkIso(day0 + (i + 1) * 3600),
      commits: i % 5 === 0 ? 2 : 0,
      authors: i % 5 === 0 ? 1 : 0,
    }));
    const dayBuckets7 = Array.from({ length: 7 }, (_, i) => ({
      start: mkIso(day0 + i * 86400),
      end: mkIso(day0 + (i + 1) * 86400),
      commits: i,
      authors: 1,
    }));
    const dayBuckets30 = Array.from({ length: 30 }, (_, i) => ({
      start: mkIso(day0 + i * 86400),
      end: mkIso(day0 + (i + 1) * 86400),
      commits: i % 4,
      authors: 1,
    }));
    const weekStart0 = Date.UTC(2026, 0, 5, 0, 0, 0) / 1000;
    const weekBuckets52 = Array.from({ length: 52 }, (_, i) => ({
      start: mkIso(weekStart0 + i * 7 * 86400),
      end: mkIso(weekStart0 + (i + 1) * 7 * 86400),
      commits: 1,
      authors: 1,
    }));
    const quarterBuckets20 = Array.from({ length: 20 }, (_, i) => {
      const y1 = 2020 + Math.floor((i * 3) / 12);
      const m1 = (i * 3) % 12;
      const y2 = 2020 + Math.floor(((i + 1) * 3) / 12);
      const m2 = ((i + 1) * 3) % 12;
      return {
        start: mkIso(Date.UTC(y1, m1, 1) / 1000),
        end: mkIso(Date.UTC(y2, m2, 1) / 1000),
        commits: i + 1,
        authors: 1,
      };
    });
    const twoMonthBuckets = [
      { start: "2020-01-01T00:00:00Z", end: "2020-03-01T00:00:00Z", commits: 2, authors: 1 },
      { start: "2020-03-01T00:00:00Z", end: "2020-05-01T00:00:00Z", commits: 3, authors: 1 },
    ];

    const captions = {
      h24: timelineMod.describeBucketUnit("hour", 1, "24h"),
      d7: timelineMod.describeBucketUnit("day", 1, "7d"),
      d30: timelineMod.describeBucketUnit("day", 1, "30d"),
      w90d: timelineMod.describeBucketUnit("week", 1, "90d"),
      w1y: timelineMod.describeBucketUnit("week", 1, "1y"),
      m1All: timelineMod.describeBucketUnit("month", 1, "all"),
      m2All: timelineMod.describeBucketUnit("month", 2, "all"),
      m3All: timelineMod.describeBucketUnit("month", 3, "all"),
      m6All: timelineMod.describeBucketUnit("month", 6, "all"),
      inferredQuarter: timelineMod.describeBucketUnit("month", null, "all", quarterBuckets20),
      inferredTwoMonth: timelineMod.describeBucketUnit("month", null, "all", twoMonthBuckets),
    };

    const summarizeTicks = (buckets, bucket, bucketStep = 1) => {
      const narrow = timelineMod.pickAxisTicks(buckets, { bucket, bucketStep, density: "narrow" });
      const medium = timelineMod.pickAxisTicks(buckets, { bucket, bucketStep, density: "medium" });
      const wide = timelineMod.pickAxisTicks(buckets, { bucket, bucketStep, density: "wide" });
      return {
        counts: { narrow: narrow.length, medium: medium.length, wide: wide.length },
        narrowLabels: narrow.map((t) => t.label),
        mediumLabels: medium.map((t) => t.label),
        wideLabels: wide.map((t) => t.label),
        allUnique: [narrow, medium, wide].every(
          (list) => new Set(list.map((t) => t.label)).size === list.length,
        ),
      };
    };

    // Review A (A2): verify `describeRepoPulse` infers 2-month and 3-month quarter steps on
    // the live wire shape WITHOUT `cadence.bucket_step` alongside explicit `bucket_step`.
    const baseAllPulse = {
      is_repo: true,
      generation: "tl-wire-1",
      scope: "default",
      window: "all",
      default_branch: "main",
      progress: { state: "ready", commits_scanned: 210, truncated: false },
      totals: {
        commits_default: 210,
        commits_all: 210,
        branches: 1,
        tags: 0,
        contributors_total: 1,
      },
      active_branches: [],
      top_contributors: [],
    };
    const inferredQuarterDesc = pulseMod.describeRepoPulse(
      { ...baseAllPulse, cadence: { unit: "month", buckets: quarterBuckets20 } },
      null,
      null,
      { isGithub: false },
    );
    assert.equal(
      inferredQuarterDesc.cadence.bucketStep,
      3,
      "Overview pulse must infer quarter step without cadence.bucket_step",
    );
    assert.equal(inferredQuarterDesc.cadence.caption, "Commits per quarter · All time");
    const inferredTwoMonthDesc = pulseMod.describeRepoPulse(
      { ...baseAllPulse, cadence: { unit: "month", buckets: twoMonthBuckets } },
      null,
      null,
      { isGithub: false },
    );
    assert.equal(
      inferredTwoMonthDesc.cadence.bucketStep,
      2,
      "Overview pulse must infer 2-month step without cadence.bucket_step",
    );
    assert.equal(inferredTwoMonthDesc.cadence.caption, "Commits per 2 months · All time");
    // Review A (A1): verify 20-quarter wide ticks keep >= 14% fractional clearance everywhere.
    const wideQuarters = inferredQuarterDesc.cadence.ticks.wide;
    for (let i = 1; i < wideQuarters.length; i += 1) {
      const gap = (wideQuarters[i].positionPct - wideQuarters[i - 1].positionPct) / 100;
      assert.ok(
        gap >= 0.14 - 1e-4,
        `Overview 20-quarter wide tick gap ${gap.toFixed(4)} < 0.14 (${wideQuarters[i - 1].label} -> ${wideQuarters[i].label})`,
      );
    }

    // Mount Overview panel on a multi-year quarterly cadence fixture and inspect rendered DOM.
    const tlDoc = createMiniDocument("git");
    const tlStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-tl", repository: "" }),
    });
    storeApi.registerPulseProjections(tlStore, {
      fetch: async (url) => {
        if (String(url).startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "tl-gen-1",
            scope: "default",
            window: "all",
            default_branch: "main",
            progress: { state: "ready", commits_scanned: 210, truncated: false },
            totals: {
              commits_default: 210,
              commits_all: 210,
              branches: 1,
              tags: 0,
              contributors_total: 1,
            },
            timeframe: {
              first_commit_at: "2020-01-01T00:00:00Z",
              last_commit_at: "2024-12-31T00:00:00Z",
            },
            cadence: { unit: "month", bucket_step: 3, buckets: quarterBuckets20 },
            active_branches: [],
            top_contributors: [],
          });
        }
        return makeResponse(404, {});
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const tlPanelEl = tlDoc.createElement("div");
    const tlMb = Object.assign(Object.create(mb), {
      objects: tlStore,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
    });
    const tlHandle = pulseMod.mountRepoPulsePanel(
      tlPanelEl,
      { path: "" },
      { root: true, isGithub: false },
      tlMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const domCaption =
      tlPanelEl.querySelector(".repo-pulse-cadence-caption")?.textContent?.trim() ?? null;
    const domTicks = tlPanelEl.querySelectorAll(".pulse-timeline-tick").map((el) => ({
      index: Number(el.getAttribute("data-tick-index")),
      label: el.textContent,
      align: el.getAttribute("data-tick-align"),
      densities: el.getAttribute("data-tick-densities"),
    }));
    const domSparkBucketsVar =
      tlPanelEl.querySelector(".repo-pulse-sparkline")?.style.getPropertyValue("--pulse-buckets") ??
      null;
    tlHandle.dispose();

    steps.push({
      step: "shared pulse-timeline-chart: describeBucketUnit, responsive pickAxisTicks, and Overview timeline DOM",
      captions,
      ticks24h: summarizeTicks(hourBuckets24, "hour", 1),
      ticks7d: summarizeTicks(dayBuckets7, "day", 1),
      ticks30dSameMonth: summarizeTicks(dayBuckets30, "day", 1),
      ticks1y: summarizeTicks(weekBuckets52, "week", 1),
      ticksQuarters: summarizeTicks(quarterBuckets20, "month", 3),
      overviewDom: {
        caption: domCaption,
        sparkBucketsVar: domSparkBucketsVar,
        tickCount: domTicks.length,
        firstTick: domTicks[0] ?? null,
        lastTick: domTicks[domTicks.length - 1] ?? null,
      },
    });
  }

  // ── Step 11: Shared `pulse-kpi-strip.js` + `pulse-digest-rows.js` Overview KPI nav & identity normalization ──
  {
    const kpiMod = await import(
      pathToFileURL(
        path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/pulse-kpi-strip.js"),
      ).href
    );
    const digestMod = await import(
      pathToFileURL(
        path.join(repoRoot, "src/metabrowser/builtin_plugins/folder/pulse-digest-rows.js"),
      ).href
    );

    const OID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const ghLookupSnap = {
      state: "current",
      attributions_by_git_id: {
        "git:aaaaaaaaaaaa": "OctoAlice",
        "git:bbbbbbbbbbbb": "OctoAlice",
      },
      attributions_by_oid: {
        [OID_A]: "WrongOidLogin",
      },
      profiles: {
        OctoAlice: {
          login: "OctoAlice",
          name: "Alice Octocat",
          avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          is_bot: false,
        },
        WrongOidLogin: {
          login: "WrongOidLogin",
          name: "Wrong Name",
          avatar_url: "https://avatars.githubusercontent.com/u/99?s=40",
          is_bot: false,
        },
      },
    };
    const lookup = digestMod.parseGitHubIdentityLookup(ghLookupSnap);
    // `attributions_by_git_id` (config alias precedence) beats `attributions_by_oid`.
    const aliasNormalized = digestMod.normalizeActorWithLookup(
      { name: "alice-laptop", contributor_id: "git:aaaaaaaaaaaa" },
      lookup,
      { commitOid: OID_A },
    );
    const deduped = digestMod.deduplicateContributorTotals(
      { active: 3, total: 5 },
      [
        { id: "git:aaaaaaaaaaaa", actor: { name: "Alice Work" } },
        { id: "git:bbbbbbbbbbbb", actor: { name: "Alice Home" } },
        { id: "git:cccccccccccc", actor: { name: "Bob Local" } },
      ],
      ghLookupSnap,
    );

    // Fallback path in `describeRepoPulse` (before `contributors-model.js` resolves, i.e. without
    // `mergeOverviewTopContributors`): duplicate canonical `gh:<login>` rows must merge commits,
    // keep the latest activity timestamp, avoid duplicate rows, and deduplicate total count.
    const fallbackPulseDesc = pulseMod.describeRepoPulse(
      {
        is_repo: true,
        scope: "default",
        window: "all",
        default_branch: "main",
        progress: { state: "ready", commits_scanned: 20, truncated: false },
        totals: {
          commits_default: 20,
          commits_all: 20,
          branches: 2,
          tags: 1,
          contributors_total: 5,
        },
        cadence: { unit: "week", buckets: [] },
        top_contributors: [
          {
            id: "git:aaaaaaaaaaaa",
            actor: { name: "Alice Work" },
            commits: 6,
            share: 0.3,
            last_commit_at: "2026-12-18T10:00:00Z",
          },
          {
            id: "git:bbbbbbbbbbbb",
            actor: { name: "Alice Home" },
            commits: 4,
            share: 0.2,
            last_commit_at: "2026-12-20T12:00:00Z",
          },
          {
            id: "gh:octoalice",
            actor: { name: "Alice Direct", login: "OctoAlice" },
            commits: 2,
            share: 0.1,
            last_commit_at: "2026-12-19T08:00:00Z",
          },
          {
            id: "git:cccccccccccc",
            actor: { name: "Bob Local" },
            commits: 8,
            share: 0.4,
            last_commit_at: "2026-12-17T08:00:00Z",
          },
        ],
      },
      null,
      null,
      { isGithub: true, githubContributorsSnapshot: ghLookupSnap },
    );
    const fallbackTopContributors = {
      total: fallbackPulseDesc.topContributors.total,
      rows: fallbackPulseDesc.topContributors.rows.map((r) => ({
        id: r.id,
        name: r.name,
        login: r.login,
        commits: r.commits,
        sharePct: r.sharePct,
        barPct: r.barPct,
        lastActiveAt: r.lastActiveAt,
      })),
    };
    assert.equal(fallbackTopContributors.total, 3);
    assert.equal(fallbackTopContributors.rows.length, 2);
    assert.equal(fallbackTopContributors.rows[0].id, "gh:OctoAlice");
    assert.equal(fallbackTopContributors.rows[0].commits, 12);
    assert.equal(fallbackTopContributors.rows[0].sharePct, 60);
    assert.equal(fallbackTopContributors.rows[0].lastActiveAt, "2026-12-20T12:00:00Z");

    // Mount Overview with GitHub metadata + contributors + pulse and click every KPI card.
    const kpiDoc = createMiniDocument("git");

    const kpiStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-kpi", repository: "github.com/octo/demo" }),
    });
    storeApi.registerPulseProjections(kpiStore, {
      fetch: async (url) => {
        const u = String(url);
        if (u.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "kpi-gen-1",
            scope: "default",
            window: "all",
            progress: {
              state: "ready",
              commits_scanned: 42,
              truncated: false,
              covers_since: null,
              reason: null,
            },
            available: false,
            reason: "over_cap",
            total_commits: 250,
            cap: 200,
            commits: [],
          });
        }
        if (u.startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "kpi-gen-1",
            scope: "default",
            window: "30d",
            default_branch: "main",
            progress: { state: "ready", commits_scanned: 42, truncated: false },
            totals: {
              commits_default: 42,
              commits_all: 48,
              commits_window: 14,
              branches: 4,
              tags: 2,
              contributors_total: 5,
              contributors_window: 3,
            },
            latest_commit: {
              type: "commit",
              id: OID_A,
              href: `/commit/${OID_A}`,
              title: "feat: unify contributor identity",
              updated_at: "2026-12-20T12:00:00Z",
              actor: { name: "alice-laptop", contributor_id: "git:aaaaaaaaaaaa" },
            },
            cadence: { unit: "day", buckets: [] },
            active_branches: [],
            top_contributors: [
              {
                id: "git:aaaaaaaaaaaa",
                actor: { name: "Alice Work" },
                commits: 6,
                last_commit_at: "2026-12-20T12:00:00Z",
              },
              {
                id: "git:bbbbbbbbbbbb",
                actor: { name: "Alice Home" },
                commits: 4,
                last_commit_at: "2026-12-19T12:00:00Z",
              },
              {
                id: "git:cccccccccccc",
                actor: { name: "Bob Local" },
                commits: 4,
                last_commit_at: "2026-12-18T12:00:00Z",
              },
            ],
          });
        }
        if (u.startsWith("/api/plugin/github/repo-metadata")) {
          return makeResponse(200, {
            state: "current",
            revision: "kpi-meta-1",
            refreshing: false,
            repository: {
              type: "repository",
              id: "root",
              url: "https://github.com/octo/demo",
              standing: {
                stars: 100,
                forks: 10,
                open_pull_requests: 3,
                open_issues: 7,
                releases_total: 2,
              },
            },
            releases: [],
          });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, ghLookupSnap);
        }
        if (u.startsWith("/api/updates")) {
          return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
        }
        return makeResponse(404, {});
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });

    const openedNav = [];
    const kpiContainer = kpiDoc.createElement("div");
    const kpiMb = Object.assign(Object.create(mb), {
      objects: kpiStore,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      navigation: {
        ...mb.navigation,
        open: async (target, opts) => {
          openedNav.push({ target, opts });
        },
        openRoute: (href) => {
          openedNav.push({ route: href });
          return true;
        },
      },
    });
    const kpiHandle = pulseMod.mountRepoPulsePanel(
      kpiContainer,
      { path: "" },
      { root: true, isGithub: true },
      kpiMb,
      {},
    );
    const kpiRecentContainer = kpiDoc.createElement("div");
    const kpiRecentHandle = pulseMod.mountRepoRecentActivityPanel(
      kpiRecentContainer,
      { path: "" },
      { root: true, isGithub: true },
      kpiMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 40));
    await turn();

    const kpiStripEl = kpiContainer.querySelector(".pulse-kpi-strip");
    const kpiNodes = kpiContainer.querySelectorAll(".pulse-kpi");
    const kpiCards = kpiNodes.map((el) => ({
      key: el.getAttribute("data-kpi-key"),
      label: el.querySelector(".pulse-kpi-label")?.textContent ?? null,
      value: el.querySelector(".pulse-kpi-value")?.textContent.replace(/\s+/g, " ").trim() ?? null,
      href: el.getAttribute("href"),
    }));
    const findKpi = (key) => kpiNodes.find((el) => el.getAttribute("data-kpi-key") === key);
    const clickEl = (el) =>
      el?.dispatchEvent({
        type: "click",
        button: 0,
        metaKey: false,
        ctrlKey: false,
        shiftKey: false,
        altKey: false,
        defaultPrevented: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
      });

    // Click Commits, Contributors, Pulls, Branches, and Releases KPI cards to verify peer-tab nav.
    clickEl(findKpi("commits"));
    clickEl(findKpi("contributors"));
    clickEl(findKpi("pulls"));
    clickEl(findKpi("branches"));
    clickEl(findKpi("releases"));

    // Verify fallback Recent Activity row (latestCommit) got normalized via `attributions_by_git_id`
    // in sibling `repo.recent-activity`, while `Pulse Overview` contains no activity stream.
    assert.equal(kpiContainer.querySelectorAll(".repo-pulse-activity-row").length, 0);
    const kpiRecentRow = kpiRecentContainer.querySelector(".repo-pulse-activity-row");
    const kpiRecentSha = kpiRecentRow?.querySelector(".repo-pulse-activity-sha");
    const kpiRecentTitle = kpiRecentRow?.querySelector(".repo-pulse-activity-title");
    assert.ok(kpiRecentRow && kpiRecentSha && kpiRecentTitle);
    assert.ok(
      kpiRecentRow.children.indexOf(kpiRecentSha) < kpiRecentRow.children.indexOf(kpiRecentTitle),
      "leading .repo-pulse-activity-sha must precede .repo-pulse-activity-title",
    );
    const titlePrefix = kpiRecentTitle.querySelector(".title-prefix");
    assert.equal(
      titlePrefix?.textContent,
      "feat:",
      "recent activity commit titles must render conventional prefixes via mb.titleNodes",
    );
    const recentActorWrap = kpiRecentContainer.querySelector(".repo-pulse-activity-actor");
    const recentActorIdentity = recentActorWrap?.querySelector(".actor-identity");
    assert.ok(
      recentActorIdentity?.classList.contains("actor-identity-icon-only"),
      "Overview Recent Activity actor must render icon-only via mb.actorIdentity",
    );
    assert.equal(
      recentActorWrap?.querySelector(".actor-name"),
      null,
      "Overview Recent Activity actor must omit visible .actor-name text",
    );
    assert.equal(
      recentActorWrap?.textContent ?? "",
      "",
      "Overview Recent Activity actor slot must render zero visible author text",
    );
    const fallbackRecentActor = recentActorIdentity?.getAttribute("aria-label") ?? null;
    const fallbackRecentActorTip = recentActorIdentity?.getAttribute("data-tip-text") ?? null;
    const fallbackRecentAvatar = recentActorWrap?.querySelector("img")?.getAttribute("src") ?? null;

    // Standalone `renderPulseKpiStrip` smoke check.
    const standaloneStrip = kpiMod.renderPulseKpiStrip(
      kpiDoc,
      [{ key: "sample", label: "Commits", primaryNodes: ["12"] }],
      { density: "compact" },
    );

    kpiHandle.dispose();
    kpiRecentHandle.dispose();

    steps.push({
      step: "shared pulse-kpi-strip and pulse-digest-rows: Overview KPI navigation and alias identity normalization",
      aliasNormalized,
      deduped,
      fallbackTopContributors,
      hasCompactStripClass: Boolean(kpiStripEl?.classList.contains("pulse-kpi-strip--compact")),
      standaloneHasClasses:
        standaloneStrip.classList.contains("pulse-kpi-strip") &&
        standaloneStrip.classList.contains("pulse-kpi-strip--compact"),
      kpiCards,
      openedNav,
      fallbackRecentActor,
      fallbackRecentActorTip,
      fallbackRecentAvatar,
    });
  }

  // ── Step 11: Per-commit stacked bars, assignCommitGroups, PR/stack brackets & Overview compact mode ──
  {
    const timelineMod = await import(pathToFileURL(timelineChartFile).href);
    const OID_SMALL = "1111111111111111111111111111111111111111";
    const OID_HUGE = "2222222222222222222222222222222222222222";
    const OID_ADD_ONLY = "3333333333333333333333333333333333333333";
    const OID_DEL_ONLY = "4444444444444444444444444444444444444444";
    const OID_EXTREME = "5555555555555555555555555555555555555555";
    const OID_BINARY = "6666666666666666666666666666666666666666";
    const OID_MERGE_PARENT = "7777777777777777777777777777777777777777";
    const OID_MERGE = "8888888888888888888888888888888888888888";
    const OID_STANDALONE = "9999999999999999999999999999999999999999";

    const eligibility = {
      readyBounded: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "ready", truncated: false },
        totals: { commits_window: 15, commits_default: 15 },
      }),
      atCap200: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "ready", truncated: false },
        totals: { commits_window: 200, commits_default: 200 },
      }),
      overCap201: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "ready", truncated: false },
        totals: { commits_window: 201, commits_default: 201 },
      }),
      zeroCommits: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "ready", truncated: false },
        totals: { commits_window: 0, commits_default: 0 },
      }),
      shallow: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: true,
        progress: { state: "ready", truncated: false },
        totals: { commits_window: 10, commits_default: 10 },
      }),
      truncated: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "ready", truncated: true },
        totals: { commits_window: 10, commits_default: 10 },
      }),
      indexing: timelineMod.canRequestCommitBars({
        is_repo: true,
        shallow: false,
        progress: { state: "indexing", truncated: false },
        totals: { commits_window: null, commits_default: null },
      }),
    };

    const sampleBars = [
      {
        oid: OID_SMALL,
        short_oid: "1111111",
        authored_at: 1766000000,
        committed_at: 1766000000,
        subject: "feat: small tweak",
        author_name: "Alice Work",
        contributor_id: "git:aaaaaaaaaaaa",
        is_bot: false,
        additions: 10,
        deletions: 5,
        files_changed: 2,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: 11,
      },
      {
        oid: OID_HUGE,
        short_oid: "2222222",
        authored_at: 1766086400,
        committed_at: 1766086400,
        subject: "refactor: big migration (#11)",
        author_name: "Alice Work",
        contributor_id: "git:aaaaaaaaaaaa",
        is_bot: false,
        additions: 4000,
        deletions: 1000,
        files_changed: 40,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: 11,
      },
      {
        oid: OID_MERGE,
        short_oid: "8888888",
        authored_at: 1766172800,
        committed_at: 1766172800,
        subject: "Merge branch feat/stack-1",
        author_name: "Bob Local",
        contributor_id: "git:bbbbbbbbbbbb",
        is_bot: false,
        additions: 0,
        deletions: 0,
        files_changed: 0,
        is_merge: true,
        parent_count: 2,
        merge_parent_oid: OID_MERGE_PARENT,
        pr_number: null,
      },
      {
        oid: OID_ADD_ONLY,
        short_oid: "3333333",
        authored_at: 1766259200,
        committed_at: 1766259200,
        subject: "docs: add guide",
        author_name: "Bob Local",
        contributor_id: "git:bbbbbbbbbbbb",
        is_bot: false,
        additions: 25,
        deletions: 0,
        files_changed: 1,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: null,
      },
      {
        oid: OID_DEL_ONLY,
        short_oid: "4444444",
        authored_at: 1766345600,
        committed_at: 1766345600,
        subject: "chore: drop dead file",
        author_name: "Bob Local",
        contributor_id: "git:bbbbbbbbbbbb",
        is_bot: false,
        additions: 0,
        deletions: 15,
        files_changed: 1,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: null,
      },
      {
        oid: OID_EXTREME,
        short_oid: "5555555",
        authored_at: 1766432000,
        committed_at: 1766432000,
        subject: "feat: mostly additions",
        author_name: "Alice Work",
        contributor_id: "git:aaaaaaaaaaaa",
        is_bot: false,
        additions: 1000,
        deletions: 1,
        files_changed: 3,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: null,
      },
      {
        oid: OID_BINARY,
        short_oid: "6666666",
        authored_at: 1766518400,
        committed_at: 1766518400,
        subject: "assets: add logo.png",
        author_name: "Alice Work",
        contributor_id: "git:aaaaaaaaaaaa",
        is_bot: false,
        additions: 0,
        deletions: 0,
        files_changed: 1,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: null,
      },
      {
        oid: OID_STANDALONE,
        short_oid: "9999999",
        authored_at: 1766604800,
        committed_at: 1766604800,
        subject: "fix: local squash (#99)",
        author_name: "Bob Local",
        contributor_id: "git:bbbbbbbbbbbb",
        is_bot: false,
        additions: 8,
        deletions: 2,
        files_changed: 1,
        is_merge: false,
        parent_count: 1,
        merge_parent_oid: null,
        pr_number: 99,
      },
    ];
    const sampleGroups = {
      available: true,
      stacks_available: true,
      truncated: false,
      pulls: [
        {
          number: 11,
          title: "Refactor storage layer",
          state: "merged",
          href: "/pull/11",
          merged_at: "2025-12-18T12:00:00Z",
          head_oid: OID_HUGE,
          merge_commit_oid: null,
          base_ref: "main",
          head_ref: "feat/storage",
          stack_number: 3,
        },
        {
          number: 12,
          title: "Merge stack layer 2",
          state: "merged",
          href: "/pull/12",
          merged_at: "2025-12-19T12:00:00Z",
          head_oid: OID_MERGE_PARENT,
          merge_commit_oid: OID_MERGE,
          base_ref: "feat/storage",
          head_ref: "feat/stack-1",
          stack_number: 3,
        },
        {
          number: 13,
          title: "Docs update",
          state: "open",
          href: "/pull/13",
          merged_at: null,
          head_oid: OID_ADD_ONLY,
          merge_commit_oid: null,
          base_ref: "main",
          head_ref: "docs/guide",
          stack_number: null,
        },
      ],
      stacks: [
        {
          number: 3,
          title: "Stack #3",
          href: "/stack/3",
          base_ref: "main",
          open: false,
          pull_numbers: [11, 12],
        },
      ],
    };
    const ghIdentSnap = {
      attributions_by_git_id: { "git:aaaaaaaaaaaa": "OctoAlice" },
      attributions_by_oid: {},
      profiles: {
        OctoAlice: { login: "OctoAlice", name: "Alice Octocat", avatar_url: null, is_bot: false },
      },
    };
    const assigned = timelineMod.assignCommitGroups(sampleBars, sampleGroups, {
      windowKey: "30d",
      githubContributorsSnapshot: ghIdentSnap,
      allowPrLinks: true,
    });
    const degraded = {
      overCap: timelineMod.describeCommitBarsChart({
        is_repo: true,
        available: false,
        reason: "over_cap",
        total_commits: 1752,
        cap: 200,
        commits: [],
      }),
      shallow: timelineMod.describeCommitBarsChart({
        is_repo: true,
        available: false,
        reason: "shallow",
        total_commits: 40,
        cap: 200,
        commits: [],
      }),
      indexing: timelineMod.describeCommitBarsChart({
        is_repo: true,
        available: false,
        reason: "indexing",
        total_commits: null,
        cap: 200,
        commits: [],
      }),
      empty: timelineMod.describeCommitBarsChart({
        is_repo: true,
        available: true,
        reason: null,
        total_commits: 0,
        cap: 200,
        commits: [],
      }),
    };

    // Mount Overview (`mountRepoPulsePanel`) with live `"git-pulse-commits"` polling (indexing -> ready)
    // and verify compact stacked bars, commit click -> `/commit/<oid>`, background click -> Activity,
    // and zero `/api/git/pulse/commits` requests when a repo is over cap (1,752 commits).
    const ovDoc = createMiniDocument("git");
    let commitBarsPolls = 0;
    const ovStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-bars", repository: "" }),
    });
    storeApi.registerPulseProjections(ovStore, {
      fetch: async (url) => {
        const u = String(url);
        if (u.startsWith("/api/git/pulse/commits")) {
          commitBarsPolls += 1;
          if (commitBarsPolls === 1) {
            return makeResponse(200, {
              is_repo: true,
              generation: "bars-idx",
              scope: "default",
              window: "all",
              progress: {
                state: "indexing",
                commits_scanned: 2,
                truncated: false,
                covers_since: null,
                reason: null,
              },
              available: false,
              reason: "indexing",
              total_commits: null,
              cap: 200,
              commits: [],
            });
          }
          return makeResponse(200, {
            is_repo: true,
            generation: "bars-ready",
            scope: "default",
            window: "all",
            progress: {
              state: "ready",
              commits_scanned: sampleBars.length,
              truncated: false,
              covers_since: null,
              reason: null,
            },
            available: true,
            reason: null,
            total_commits: sampleBars.length,
            cap: 200,
            commits: sampleBars,
          });
        }
        if (u.startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "bars-ready",
            scope: "default",
            window: "all",
            default_branch: "main",
            shallow: false,
            progress: { state: "ready", commits_scanned: sampleBars.length, truncated: false },
            totals: {
              commits_default: sampleBars.length,
              commits_all: sampleBars.length,
              commits_window: sampleBars.length,
              branches: 2,
              tags: 1,
              contributors_total: 2,
              contributors_window: 2,
            },
            cadence: {
              unit: "day",
              buckets: [
                {
                  start: "2025-12-18T00:00:00Z",
                  end: "2025-12-19T00:00:00Z",
                  commits: 4,
                  authors: 2,
                },
                {
                  start: "2025-12-24T00:00:00Z",
                  end: "2025-12-25T00:00:00Z",
                  commits: 4,
                  authors: 2,
                },
              ],
            },
            active_branches: [],
            top_contributors: [],
          });
        }
        if (u.startsWith("/api/updates")) {
          return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
        }
        return makeResponse(404, {});
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const ovNavCalls = [];
    const ovContainer = ovDoc.createElement("div");
    const ovMb = Object.assign(Object.create(mb), {
      objects: ovStore,
      fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      navigation: {
        ...mb.navigation,
        open: async (target, opts) => {
          ovNavCalls.push({ target, opts });
        },
        openRoute: (href) => {
          ovNavCalls.push({ route: href });
          return true;
        },
      },
    });
    const ovHandle = pulseMod.mountRepoPulsePanel(
      ovContainer,
      { path: "" },
      { root: true, isGithub: false },
      ovMb,
      {},
    );
    await new Promise((r) => setTimeout(r, 40));
    await turn();

    const ovBarSlots = ovContainer.querySelectorAll(".pulse-commit-bar-slot");
    const firstOvSlot = ovBarSlots[0];
    firstOvSlot?.dispatchEvent({
      type: "click",
      button: 0,
      metaKey: false,
      ctrlKey: false,
      shiftKey: false,
      altKey: false,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
      stopPropagation() {},
    });
    const ovPlot = ovContainer.querySelector(".pulse-commit-bars--compact");
    ovPlot?.dispatchEvent({
      type: "click",
      target: ovPlot,
      button: 0,
      metaKey: false,
      ctrlKey: false,
      shiftKey: false,
      altKey: false,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
      stopPropagation() {},
    });
    const overviewCompactDom = {
      polledToReady: commitBarsPolls === 2,
      barCount: ovBarSlots.length,
      addSegCount: ovContainer.querySelectorAll(".pulse-commit-seg-add").length,
      delSegCount: ovContainer.querySelectorAll(".pulse-commit-seg-del").length,
      mergeSegCount: ovContainer.querySelectorAll(".pulse-commit-seg-merge").length,
      emptySegCount: ovContainer.querySelectorAll(".pulse-commit-seg-empty").length,
      bracketCount: ovContainer.querySelectorAll(".pulse-commit-bracket").length,
      caption:
        ovContainer.querySelector(".repo-pulse-cadence-caption")?.textContent?.trim() ?? null,
      navCalls: ovNavCalls,
    };
    ovHandle.dispose();

    // Over-cap repo (`commits_default: 1752`) makes 0 `/api/git/pulse/commits` requests and
    // falls back seamlessly to bucketed `.repo-pulse-spark-bar`.
    const busyDoc = createMiniDocument("git");
    let busyCommitBarCalls = 0;
    const busyStore = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-busy", repository: "" }),
    });
    storeApi.registerPulseProjections(busyStore, {
      fetch: async (url) => {
        const u = String(url);
        if (u.startsWith("/api/git/pulse/commits")) {
          busyCommitBarCalls += 1;
          return makeResponse(200, {
            is_repo: true,
            available: false,
            reason: "over_cap",
            commits: [],
          });
        }
        if (u.startsWith("/api/git/pulse")) {
          return makeResponse(200, {
            is_repo: true,
            generation: "busy-1",
            scope: "default",
            window: "all",
            default_branch: "main",
            shallow: false,
            progress: { state: "ready", commits_scanned: 1752, truncated: false },
            totals: {
              commits_default: 1752,
              commits_all: 1752,
              commits_window: 1752,
              branches: 5,
              tags: 3,
              contributors_total: 12,
              contributors_window: 12,
            },
            cadence: {
              unit: "week",
              buckets: [
                {
                  start: "2025-11-01T00:00:00Z",
                  end: "2025-11-08T00:00:00Z",
                  commits: 400,
                  authors: 5,
                },
                {
                  start: "2025-11-08T00:00:00Z",
                  end: "2025-11-15T00:00:00Z",
                  commits: 600,
                  authors: 6,
                },
              ],
            },
            active_branches: [],
            top_contributors: [],
          });
        }
        if (u.startsWith("/api/updates")) {
          return makeResponse(200, { is_repo: true, rows: [], sources: [], counts_by_kind: {} });
        }
        return makeResponse(404, {});
      },
      gitPollIntervalMs: 5,
      metadataPollIntervalMs: 5,
    });
    const busyContainer = busyDoc.createElement("div");
    const busyHandle = pulseMod.mountRepoPulsePanel(
      busyContainer,
      { path: "" },
      { root: true, isGithub: false },
      Object.assign(Object.create(mb), {
        objects: busyStore,
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      }),
      {},
    );
    await new Promise((r) => setTimeout(r, 30));
    await turn();
    const busyOverviewFallback = {
      commitBarCalls: busyCommitBarCalls,
      bucketedBarCount: busyContainer.querySelectorAll(".repo-pulse-spark-bar").length,
      stackedBarCount: busyContainer.querySelectorAll(".pulse-commit-bar-slot").length,
      caption:
        busyContainer.querySelector(".repo-pulse-cadence-caption")?.textContent?.trim() ?? null,
    };
    busyHandle.dispose();

    // A2 + A5: dense `n = 200` single-commit PR brackets render at `micro` tier with
    // `data-commit-density="dense"` and no empty `.pulse-commit-bracket-label` nodes, while
    // `CommitStackBracket.linkable` honors `allowPrLinks` symmetrically with `CommitPrBracket`.
    const denseCommits = Array.from({ length: 200 }, (_, i) => ({
      oid: `${(i + 1).toString(16).padStart(40, "0")}`,
      authored_at: 1796000000 + i * 3600,
      committed_at: 1796000000 + i * 3600,
      subject: `feat: dense commit (#${i + 1})`,
      pr_number: i + 1,
      author_name: "Alice Work",
      contributor_id: "git:aaaaaaaaaaaa",
      is_bot: false,
      additions: 10 + (i % 50),
      deletions: 2 + (i % 10),
      files_changed: 1,
      is_merge: false,
      parent_count: 1,
      merge_parent_oid: null,
    }));
    const denseModel = timelineMod.describeCommitBarsChart(
      { available: true, cap: 200, total_commits: 200, commits: denseCommits },
      null,
      { windowKey: "30d", allowPrLinks: true },
    );
    const denseDoc = createMiniDocument("git");
    const denseEl = timelineMod.renderStackedCommitChart(denseDoc, denseModel, { compact: false });
    const densePrTrack = denseEl.querySelector(".pulse-commit-brackets-pr");
    const denseBracketNodes = denseEl.querySelectorAll(".pulse-commit-bracket--pr");
    assert.equal(denseModel.prBrackets.length, 200);
    assert.equal(densePrTrack?.getAttribute("data-commit-density"), "dense");
    assert.equal(
      denseBracketNodes.every((el) => el.getAttribute("data-bracket-tier") === "micro"),
      true,
    );
    assert.equal(denseEl.querySelectorAll(".pulse-commit-bracket-label").length, 0);

    // Non-linkable (`allowPrLinks: false`) keeps BOTH PR and Stack brackets as non-link `<span>`.
    const nonLinkableModel = timelineMod.describeCommitBarsChart(
      { available: true, cap: 200, total_commits: sampleBars.length, commits: sampleBars },
      sampleGroups,
      { windowKey: "30d", allowPrLinks: false },
    );
    const nonLinkableEl = timelineMod.renderStackedCommitChart(
      createMiniDocument("git"),
      nonLinkableModel,
      { compact: false },
    );
    assert.equal(nonLinkableModel.stackBrackets[0]?.linkable, false);
    assert.equal(nonLinkableEl.querySelector(".pulse-commit-bracket--stack")?.tagName, "SPAN");
    assert.equal(
      nonLinkableEl.querySelector(".pulse-commit-bracket--stack")?.getAttribute("href") ?? null,
      null,
    );

    steps.push({
      step: "stacked per-commit bars: assignCommitGroups, PR/stack hierarchy, scaling, and Overview compact chart + graceful fallback",
      eligibility,
      assignedSummary: {
        caption: assigned.caption,
        stats: assigned.stats,
        bars: assigned.commits.map((c) => ({
          shortOid: c.shortOid,
          barKind: c.barKind,
          totalHeightPct: c.totalHeightPct,
          addPctOfBar: c.addPctOfBar,
          delPctOfBar: c.delPctOfBar,
          authorName: c.authorName,
          authorLogin: c.authorLogin,
          prNumber: c.prNumber,
          prFromCatalog: c.prFromCatalog,
          stackNumber: c.stackNumber,
        })),
        prBrackets: assigned.prBrackets.map((b) => ({
          number: b.number,
          label: b.label,
          startIndex: b.startIndex,
          endIndex: b.endIndex,
          fromCatalog: b.fromCatalog,
          linkable: b.linkable,
          stackNumber: b.stackNumber,
        })),
        stackBrackets: assigned.stackBrackets.map((b) => ({
          number: b.number,
          label: b.label,
          startIndex: b.startIndex,
          endIndex: b.endIndex,
          linkable: b.linkable,
          pullNumbers: b.pullNumbers,
        })),
        tickCounts: {
          narrow: assigned.ticks.narrow.length,
          medium: assigned.ticks.medium.length,
          wide: assigned.ticks.wide.length,
        },
      },
      degraded: {
        overCap: {
          available: degraded.overCap.available,
          mode: degraded.overCap.mode,
          reason: degraded.overCap.reason,
        },
        shallow: {
          available: degraded.shallow.available,
          mode: degraded.shallow.mode,
          reason: degraded.shallow.reason,
        },
        indexing: {
          available: degraded.indexing.available,
          mode: degraded.indexing.mode,
          reason: degraded.indexing.reason,
        },
        empty: {
          available: degraded.empty.available,
          mode: degraded.empty.mode,
          reason: degraded.empty.reason,
        },
      },
      overviewCompactDom,
      busyOverviewFallback,
      dense200AndLinkable: {
        prBracketCount: denseBracketNodes.length,
        prTrackDensity: densePrTrack?.getAttribute("data-commit-density") ?? null,
        allMicroTier: denseBracketNodes.every(
          (el) => el.getAttribute("data-bracket-tier") === "micro",
        ),
        microLabelCount: denseEl.querySelectorAll(".pulse-commit-bracket-label").length,
        nonLinkableStackLinkable: nonLinkableModel.stackBrackets[0]?.linkable ?? null,
        nonLinkableStackTag:
          nonLinkableEl.querySelector(".pulse-commit-bracket--stack")?.tagName ?? null,
      },
    });
  }

  // ── Step 12: Overview two-section split (`Pulse Overview` & `Recent Activity`) ──
  {
    const splitDoc = createMiniDocument("git");
    const prevDoc = globalThis.document;
    globalThis.document = splitDoc;
    try {
      const fetchCounts = { pulse: 0, updates: 0, meta: 0, ghContrib: 0 };
      const splitStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-split", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(splitStore, {
        fetch: async (url) => {
          const u = String(url);
          if (u.startsWith("/api/git/pulse/commits")) {
            return makeResponse(200, {
              is_repo: true,
              generation: "split-gen-1",
              scope: "default",
              window: "all",
              progress: { state: "ready", commits_scanned: 250, truncated: false },
              available: false,
              reason: "over_cap",
              total_commits: 250,
              cap: 200,
              commits: [],
            });
          }
          if (u.startsWith("/api/git/pulse")) {
            fetchCounts.pulse += 1;
            return makeResponse(200, {
              is_repo: true,
              generation: "split-gen-1",
              scope: "default",
              window: "all",
              default_branch: "main",
              progress: { state: "ready", commits_scanned: 250, truncated: false },
              totals: {
                commits_default: 250,
                commits_all: 260,
                branches: 3,
                tags: 2,
                contributors_total: 2,
              },
              latest_commit: {
                type: "commit",
                id: "abcdef1234567890abcdef1234567890abcdef12",
                href: "/commit/abcdef1234567890abcdef1234567890abcdef12",
                title: "feat: split overview sections",
                updated_at: "2026-12-20T12:00:00Z",
                actor: { name: "Alice", login: "alice", avatar_url: null },
              },
              cadence: {
                unit: "week",
                buckets: [
                  {
                    start: "2026-12-14T00:00:00Z",
                    end: "2026-12-21T00:00:00Z",
                    commits: 12,
                    authors: 2,
                  },
                ],
              },
              active_branches: [
                {
                  name: "main",
                  oid: "abcdef1234567890abcdef1234567890abcdef12",
                  updated_at: "2026-12-20T12:00:00Z",
                  is_default: true,
                },
                {
                  name: "feat/overview",
                  oid: "1111111234567890abcdef1234567890abcdef12",
                  updated_at: "2026-12-19T12:00:00Z",
                  is_default: false,
                },
                {
                  name: "feat/rail",
                  oid: "2222222234567890abcdef1234567890abcdef12",
                  updated_at: "2026-12-18T12:00:00Z",
                  is_default: false,
                },
              ],
              top_contributors: [
                {
                  id: "git:alice",
                  actor: { name: "Alice", login: "alice", avatar_url: null },
                  commits: 180,
                  share: 0.72,
                  last_commit_at: "2026-12-20T12:00:00Z",
                },
                {
                  id: "git:bob",
                  actor: { name: "Bob", login: null, avatar_url: null },
                  commits: 70,
                  share: 0.28,
                  last_commit_at: "2026-12-18T12:00:00Z",
                },
              ],
            });
          }
          if (u.startsWith("/api/updates")) {
            fetchCounts.updates += 1;
            return makeResponse(200, {
              is_repo: true,
              rows: [
                {
                  type: "event",
                  id: "pull-merged-52",
                  kind: "merged",
                  title: "Split Pulse and Activity tabs",
                  href: "/pull/52",
                  updated_at: "2026-12-20T14:00:00Z",
                  actor: { name: "Alice", login: "alice", avatar_url: null },
                  subject: { type: "pull-request", id: "52" },
                  detail: {},
                },
                {
                  type: "event",
                  id: "rel-2",
                  kind: "release",
                  title: "Published release v2.0.0",
                  href: "/view/#pulse-releases",
                  updated_at: "2026-12-20T10:00:00Z",
                  actor: { name: "Alice", login: "alice", avatar_url: null },
                  subject: { type: "release", id: "RE_2" },
                  detail: { tag_name: "v2.0.0" },
                },
              ],
              sources: [],
              counts_by_kind: {},
            });
          }
          if (u.startsWith("/api/plugin/github/repo-metadata")) {
            fetchCounts.meta += 1;
            return makeResponse(200, {
              state: "current",
              revision: "split-meta-1",
              refreshing: false,
              repository: {
                type: "repository",
                id: "root",
                url: "https://github.com/octo/demo",
                standing: {
                  stars: 100,
                  forks: 10,
                  watchers: 5,
                  description: "Repository overview.",
                  open_pull_requests: 2,
                  open_issues: 3,
                  releases_total: 7,
                  latest_release: {
                    tag_name: "v2.0.0",
                    title: "Release 2.0",
                    published_at: "2026-12-20T10:00:00Z",
                    url: "https://github.com/octo/demo/releases/tag/v2.0.0",
                    is_prerelease: false,
                  },
                },
              },
              releases_total: 7,
              releases: [
                {
                  tag_name: "v2.1.0-draft",
                  title: "Draft 2.1",
                  published_at: "2026-12-21T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v2.1.0-draft",
                  is_prerelease: false,
                  is_draft: true,
                },
                {
                  tag_name: "v2.0.0",
                  title: "Release 2.0",
                  published_at: "2026-12-20T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v2.0.0",
                  is_prerelease: false,
                  is_draft: false,
                },
                {
                  tag_name: "v1.9.0",
                  title: "Release 1.9",
                  published_at: "2026-12-15T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v1.9.0",
                  is_prerelease: false,
                  is_draft: false,
                },
                {
                  tag_name: "v1.8.0",
                  title: "v1.8.0",
                  published_at: "2026-12-01T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v1.8.0",
                  is_prerelease: false,
                  is_draft: false,
                },
                {
                  tag_name: "v1.7.0-rc.1",
                  title: "Release 1.7 RC1",
                  published_at: "2026-11-20T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v1.7.0-rc.1",
                  is_prerelease: true,
                  is_draft: false,
                },
                {
                  tag_name: "v1.6.0",
                  title: "Release 1.6",
                  published_at: "2026-11-01T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v1.6.0",
                  is_prerelease: false,
                  is_draft: false,
                },
                {
                  tag_name: "v1.5.0",
                  title: "Release 1.5",
                  published_at: "2026-10-15T10:00:00Z",
                  url: "https://github.com/octo/demo/releases/tag/v1.5.0",
                  is_prerelease: false,
                  is_draft: false,
                },
              ],
            });
          }
          if (u.startsWith("/api/plugin/github/contributors")) {
            fetchCounts.ghContrib += 1;
            return makeResponse(200, {
              state: "absent",
              reason: "not_logged_in",
              freshness: "absent",
              refreshing: false,
              last_refresh: null,
              attributions_by_oid: {},
              attributions_by_git_id: {},
              profiles: {},
              pulls_by_login: {},
              pulls_limited: false,
              recent_pulls: [],
            });
          }
          return makeResponse(404, {});
        },
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });

      const prefsStore = new Map();
      const splitNavCalls = [];
      const splitMb = Object.assign(Object.create(mb), {
        objects: splitStore,
        prefs: {
          get: (key, fallback) => (prefsStore.has(key) ? prefsStore.get(key) : fallback),
          set: (key, value) => {
            prefsStore.set(key, structuredClone(value));
            return true;
          },
        },
        folderContext: {
          subscribe: () => () => {},
        },
        viewState: {
          isActive: () => true,
          subscribeActive: () => () => {},
        },
        setViewPrintState() {},
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
        navigation: {
          ...mb.navigation,
          open: async (target, opts) => {
            splitNavCalls.push({ target, opts });
          },
          openRoute: (href) => {
            splitNavCalls.push({ route: href });
            return true;
          },
        },
      });

      const splitDescriptors = [
        { id: "repo.pulse", ...pulseMod.createRepoPulsePanel(splitMb) },
        { id: "repo.recent-activity", ...pulseMod.createRepoRecentActivityPanel(splitMb) },
        {
          id: "folder.file-overview",
          label: "Files Summary",
          placement: "summary",
          presentation: "surface",
          collapsible: true,
          defaultExpanded: true,
          resolve: () => ({ key: "", data: null }),
          mount: () => ({ dispose() {} }),
        },
        {
          id: "folder.readme",
          label: "README",
          placement: "content",
          presentation: "document",
          collapsible: true,
          defaultExpanded: true,
          resolve: () => ({ key: "README.md", data: null }),
          mount: () => ({ dispose() {} }),
        },
      ].sort(registryMod.comparePanels);

      const host1 = splitDoc.createElement("div");
      const ov1 = overviewMod.mountOverview(host1, { path: "", raw: {} }, splitMb, {
        listPanels: () => splitDescriptors,
      });
      await ov1.ready;
      await new Promise((r) => setTimeout(r, 40));
      await turn();

      const stack1 = host1.children[0];
      const topSlots = stack1.children;
      const pulseSlot = topSlots[0];
      const recentSlot = topSlots[1];
      const pulseToggle = pulseSlot.children[0].children[0];
      const pulseAction = pulseSlot.children[0].children[1];
      const recentToggle = recentSlot.children[0].children[0];
      const recentAction = recentSlot.children[0].children[1];

      const clickEvent = () => ({
        type: "click",
        button: 0,
        metaKey: false,
        ctrlKey: false,
        shiftKey: false,
        altKey: false,
        defaultPrevented: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
      });
      pulseAction.dispatchEvent(clickEvent());
      recentAction.dispatchEvent(clickEvent());
      pulseSlot.querySelector(".repo-pulse-all-branches")?.dispatchEvent(clickEvent());
      pulseSlot.querySelector(".repo-pulse-all-releases")?.dispatchEvent(clickEvent());
      const railReleaseLinks = pulseSlot.querySelectorAll(".repo-pulse-rail-release-link");
      railReleaseLinks[0]?.dispatchEvent(clickEvent());
      const railReleasesLabelHtml =
        pulseSlot
          .querySelector(".repo-pulse-rail-releases")
          ?.querySelector(".repo-pulse-rail-label")?.innerHTML ?? "";
      const railReleasesSummary = {
        hasTally7:
          railReleasesLabelHtml.includes("heading-tally") && railReleasesLabelHtml.includes("7"),
        allReleasesHref:
          pulseSlot.querySelector(".repo-pulse-all-releases")?.getAttribute("href") ?? null,
        rows: railReleaseLinks.map((linkEl) => {
          const ageChild =
            linkEl.querySelector(".repo-pulse-rail-release-age")?.children[0] ?? null;
          return {
            tag: linkEl.querySelector(".git-ref-label")?.textContent?.trim() ?? "",
            href: linkEl.getAttribute("href"),
            rowTip: linkEl.getAttribute("data-tip-text"),
            hasAgeText: Boolean(ageChild?.textContent?.trim()),
            ageHasTip: Boolean(ageChild?.getAttribute("data-tip-text")),
          };
        }),
      };

      // Collapse Pulse Overview independently -> Recent Activity remains expanded and persists across remount.
      pulseToggle.dispatchEvent(clickEvent());
      const afterCollapsePulse = {
        pulseExpanded: pulseToggle.getAttribute("aria-expanded"),
        recentExpanded: recentToggle.getAttribute("aria-expanded"),
      };
      ov1.dispose();

      const host2 = splitDoc.createElement("div");
      const ov2 = overviewMod.mountOverview(host2, { path: "", raw: {} }, splitMb, {
        listPanels: () => splitDescriptors,
      });
      await ov2.ready;
      await turn();
      const stack2 = host2.children[0];
      const afterRemount1 = {
        pulseExpanded: stack2.children[0].children[0].children[0].getAttribute("aria-expanded"),
        recentExpanded: stack2.children[1].children[0].children[0].getAttribute("aria-expanded"),
      };
      // Now expand Pulse Overview and collapse Recent Activity -> remount preserves the inverse independently.
      stack2.children[0].children[0].children[0].dispatchEvent(clickEvent());
      stack2.children[1].children[0].children[0].dispatchEvent(clickEvent());
      ov2.dispose();

      const host3 = splitDoc.createElement("div");
      const ov3 = overviewMod.mountOverview(host3, { path: "", raw: {} }, splitMb, {
        listPanels: () => splitDescriptors,
      });
      await ov3.ready;
      await turn();
      const stack3 = host3.children[0];
      const afterRemount2 = {
        pulseExpanded: stack3.children[0].children[0].children[0].getAttribute("aria-expanded"),
        recentExpanded: stack3.children[1].children[0].children[0].getAttribute("aria-expanded"),
      };
      ov3.dispose();

      steps.push({
        step: "Overview two-section split: sibling Pulse Overview & Recent Activity, independent persisted collapse, heading actions, zero duplicate fetches",
        panelOrderIds: topSlots.map((s) => s.dataset.panelId),
        sectionNames: topSlots.map((s) => s.dataset.section ?? null),
        siblingSectionsNotNested:
          topSlots.length === 4 &&
          pulseSlot.querySelectorAll(".folder-overview-panel").length === 0 &&
          recentSlot.querySelectorAll(".folder-overview-panel").length === 0,
        headingActions: {
          pulseLabel: pulseAction.textContent,
          pulseHref: pulseAction.getAttribute("href"),
          pulseActionInsideToggle: pulseToggle.contains(pulseAction),
          recentLabel: recentAction.textContent,
          recentHref: recentAction.getAttribute("href"),
          recentActionInsideToggle: recentToggle.contains(recentAction),
        },
        pulseHasNoActivityRows: pulseSlot.querySelectorAll(".repo-pulse-activity-row").length === 0,
        pulseDigestHasNoReleaseRows:
          pulseSlot.querySelectorAll(".repo-pulse-release-row").length === 0,
        pulseBranchRows: pulseSlot.querySelectorAll(".repo-pulse-branch-row").length,
        railReleases: railReleasesSummary,
        recentActivityTitles: recentSlot
          .querySelectorAll(".repo-pulse-activity-title")
          .map((el) => el.textContent.trim()),
        sharedFetchCounts: { ...fetchCounts },
        navCalls: splitNavCalls,
        afterCollapsePulse,
        afterRemount1,
        afterRemount2,
      });
    } finally {
      globalThis.document = prevDoc;
    }
  }

  // ── Step 14 (mb-qdt9): Decoupled Recent Activity, Pulse Overview loading preservation, & root Overview idle preload gating ──
  {
    const prevDoc = globalThis.document;
    try {
      // 14a. Decoupled Recent Activity starts `/api/updates` immediately while `git-pulse` is still indexing,
      // AND `.repo-pulse-loading` keeps exact DOM identity while `repo-metadata` arrives mid-indexing!
      const decoupledDoc = createMiniDocument("git");
      globalThis.document = decoupledDoc;
      /** @type {string[]} */
      const decoupledReqs = [];
      let releasePulseIndex = () => {};
      const pulseIndexGate = new Promise((resolve) => {
        releasePulseIndex = resolve;
      });
      let pulsePoll = 0;
      const decoupledFetch = async (url) => {
        const u = String(url);
        decoupledReqs.push(u);
        if (u.startsWith("/api/git/pulse/commits")) {
          return makeResponse(200, {
            is_repo: true,
            available: false,
            reason: "over_cap",
            commits: [],
          });
        }
        if (u.startsWith("/api/git/pulse")) {
          pulsePoll += 1;
          if (pulsePoll === 1) {
            return makeResponse(200, {
              is_repo: true,
              generation: "idx-0",
              window: "all",
              scope: "default",
              default_branch: "main",
              served_ref: "main",
              progress: { state: "indexing", commits_scanned: 1, truncated: false, reason: null },
              totals: {
                commits_default: 0,
                commits_all: 0,
                branches: 0,
                tags: 0,
                contributors_total: 0,
              },
              cadence: { unit: "week", buckets: [] },
              top_contributors: [],
              active_branches: [],
            });
          }
          await pulseIndexGate;
          return makeResponse(200, {
            is_repo: true,
            generation: "idx-ready",
            window: "all",
            scope: "default",
            default_branch: "main",
            served_ref: "main",
            progress: { state: "ready", commits_scanned: 5, truncated: false, reason: null },
            totals: {
              commits_default: 5,
              commits_all: 5,
              branches: 1,
              tags: 0,
              contributors_total: 1,
            },
            cadence: { unit: "week", buckets: [] },
            top_contributors: [],
            active_branches: [],
          });
        }
        if (u.startsWith("/api/updates")) {
          return makeResponse(200, {
            is_repo: true,
            rows: [
              {
                type: "event",
                id: "ev-early-1",
                kind: "commit",
                title: "Early updates row painted while git-pulse indexes",
                href: "/commit/1111111111111111111111111111111111111111",
                updated_at: "2026-12-20T15:00:00Z",
                actor: { name: "Alice" },
              },
            ],
            sources: [],
            counts_by_kind: {},
          });
        }
        if (u.startsWith("/api/plugin/github/repo-metadata")) {
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            revision: "meta-rev-early",
            refreshing: false,
            last_refresh: { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
            repository: {
              type: "repository",
              id: "root",
              href: "/view/",
              title: "octo/demo",
              updated_at: "2026-12-20T15:00:00Z",
              standing: {
                stars: 42,
                forks: 3,
                watchers: 5,
                open_issues: 1,
                open_pull_requests: 2,
                releases_total: 7,
              },
            },
            releases: [],
            releases_total: 7,
          });
        }
        if (u.startsWith("/api/plugin/github/contributors")) {
          return makeResponse(200, {
            state: "current",
            reason: null,
            freshness: "current",
            refreshing: false,
            last_refresh: null,
            attributions_by_git_id: {},
            attributions_by_oid: {},
            profiles: {},
            pulls_by_login: {},
            pulls_limited: false,
            recent_pulls: [],
          });
        }
        throw new Error(`Unexpected Step 14a fetch ${u}`);
      };
      const decoupledStore = storeApi.createObjectStore({
        getScope: () => ({ revision: "rev-decoupled", repository: "github.com/octo/demo" }),
      });
      storeApi.registerPulseProjections(decoupledStore, {
        fetch: decoupledFetch,
        gitPollIntervalMs: 5,
        metadataPollIntervalMs: 5,
      });
      const decoupledMb = Object.assign(Object.create(mb), {
        objects: decoupledStore,
        whenIdle: undefined,
        fileCatalog: { snapshot: () => ({ complete: true, files: [] }), subscribe: () => () => {} },
      });
      const pulseHost = decoupledDoc.createElement("div");
      const recentHost = decoupledDoc.createElement("div");
      const pHandle = pulseMod.mountRepoPulsePanel(
        pulseHost,
        { path: "" },
        { root: true, isGithub: true },
        decoupledMb,
        {},
      );
      const rHandle = pulseMod.mountRepoRecentActivityPanel(
        recentHost,
        { path: "" },
        { root: true, isGithub: true },
        decoupledMb,
        {},
      );
      const waitForCondition = async (predicate, label, timeoutMs = 5000) => {
        const deadline = Date.now() + timeoutMs;
        while (!predicate()) {
          if (Date.now() >= deadline) {
            throw new Error(`Timed out waiting for ${label}`);
          }
          await new Promise((r) => setTimeout(r, 5));
        }
        await turn();
      };
      const pulseLoadingBeforeMeta = pulseHost.querySelector(".repo-pulse-loading");
      assert.ok(pulseLoadingBeforeMeta, "expected Pulse Overview loading node while indexing");
      await waitForCondition(
        () =>
          recentHost.querySelectorAll(".repo-pulse-activity-title").length > 0 &&
          decoupledStore.peekProjection({ name: "repo-metadata" }) !== undefined,
        "Recent Activity painted and repo-metadata settled while git-pulse indexes",
      );
      const pulseLoadingAfterMeta = pulseHost.querySelector(".repo-pulse-loading");
      const pulseLoadingPreserved =
        Boolean(pulseLoadingBeforeMeta) && pulseLoadingBeforeMeta === pulseLoadingAfterMeta;
      const updatesStartedWhilePulseIndexing = decoupledReqs.some((r) =>
        r.startsWith("/api/updates"),
      );
      const recentPaintedWhilePulseIndexing = recentHost
        .querySelectorAll(".repo-pulse-activity-title")
        .map((el) => el.textContent.trim());
      assert.equal(pulseLoadingPreserved, true);
      assert.equal(updatesStartedWhilePulseIndexing, true);
      assert.deepEqual(recentPaintedWhilePulseIndexing, [
        "Early updates row painted while git-pulse indexes",
      ]);
      releasePulseIndex();
      await waitForCondition(
        () => !pulseHost.querySelector(".repo-pulse-loading"),
        "Overview loading cleared after git-pulse settled",
      );
      pHandle.dispose();
      rHandle.dispose();

      // 14b. Idle preloader runs on GitHub root (warming Treemap/Pulse/Activity/Contributors
      // exact keys + unconditional `github-releases` + non-blocking stylesheet attach),
      // stays quiet during active `rate_limited` holds (A5), warms local-only Git with 0 GitHub calls,
      // and NEVER runs on plain folders or subfolders!
      async function runPreloadScenario({
        rootKind,
        path,
        isGithub,
        releasesTotal,
        metaRateLimitResetAt = null,
        budgetHoldMs = 0,
      }) {
        // The store's clock and timers: a budget hold on the metadata lifts when the
        // scenario moves the clock past it.
        let clockNow = Date.now();
        const budgetHoldUntil = budgetHoldMs > 0 ? clockNow + budgetHoldMs : null;
        const storeTimers = new Map();
        let nextTimer = 1;
        const scenarioDoc = createMiniDocument(rootKind);
        scenarioDoc.head = scenarioDoc.createElement("head");
        globalThis.document = scenarioDoc;
        /** @type {Array<{method: string, url: string, body: unknown}>} */
        const reqs = [];
        /** @type {Array<() => void>} */
        const idleQueue = [];
        let inFlightFetches = 0;
        const scenarioFetch = async (url, init = {}) => {
          inFlightFetches += 1;
          try {
            const u = String(url);
            const method = init.method ?? "GET";
            const body = init.body ? JSON.parse(String(init.body)) : null;
            reqs.push({ method, url: u, body });
            if (u.startsWith("/api/updates")) {
              return makeResponse(200, {
                is_repo: rootKind !== "folder",
                window: u.includes("window=all") ? "all" : "30d",
                scope: "default",
                generation: "u-1",
                anchored_now: 1766242800,
                sources: [
                  { id: "git", state: "ready", covers_since: null, reason: null },
                  ...(isGithub
                    ? [{ id: "github-activity", state: "ready", covers_since: null, reason: null }]
                    : []),
                ],
                rows: [],
                counts_by_kind: {},
                raw_counts_by_kind: {},
                next_after: null,
              });
            }
            if (u.startsWith("/api/git/pulse/commits")) {
              return makeResponse(200, {
                is_repo: true,
                available: false,
                reason: "over_cap",
                commits: [],
              });
            }
            if (u.startsWith("/api/git/pulse")) {
              return makeResponse(200, {
                is_repo: rootKind !== "folder",
                generation: "g-1",
                window: u.includes("window=30d") ? "30d" : "all",
                scope: "default",
                default_branch: "main",
                served_ref: "main",
                progress: { state: "ready", commits_scanned: 5, truncated: false, reason: null },
                totals: {
                  commits_default: 5,
                  commits_all: 5,
                  branches: 1,
                  tags: 0,
                  contributors_total: 1,
                },
                cadence: { unit: "week", buckets: [] },
                top_contributors: [],
                active_branches: [],
              });
            }
            if (u.startsWith("/api/git/contributors")) {
              return makeResponse(200, {
                is_repo: true,
                generation: "gc-1",
                window: "all",
                scope: "default",
                progress: { state: "ready", commits_scanned: 5, truncated: false, reason: null },
                totals: {
                  contributors_total: 1,
                  contributors_matching: 1,
                  contributors_active_30d: 1,
                },
                rows: [],
                next_after: null,
              });
            }
            if (u.startsWith("/api/plugin/github/repo-metadata")) {
              const rateLimited = metaRateLimitResetAt !== null;
              const budgetHeld = budgetHoldUntil !== null && clockNow < budgetHoldUntil;
              return makeResponse(200, {
                state: "current",
                reason: rateLimited ? "rate_limited" : null,
                freshness: "current",
                revision: "meta-1",
                refreshing: false,
                // The server names a rate limit that still holds as the envelope's hold.
                hold: rateLimited
                  ? { reason: "rate_limit", retry_at: metaRateLimitResetAt }
                  : budgetHeld
                    ? { reason: "budget_floor", retry_at: new Date(budgetHoldUntil).toISOString() }
                    : null,
                last_refresh: rateLimited
                  ? {
                      outcome: "rate_limited",
                      at: "2026-12-20T15:00:00Z",
                      reset_at: metaRateLimitResetAt,
                    }
                  : { outcome: "succeeded", at: "2026-12-20T15:00:00Z" },
                repository: {
                  type: "repository",
                  id: "root",
                  href: "/view/",
                  title: "octo/demo",
                  updated_at: "2026-12-20T15:00:00Z",
                  standing: { releases_total: releasesTotal },
                },
                releases: [],
                releases_total: releasesTotal,
              });
            }
            if (u.startsWith("/api/plugin/github/contributors")) {
              return makeResponse(200, {
                state: "current",
                reason: null,
                freshness: "current",
                refreshing: false,
                last_refresh: null,
                attributions_by_git_id: {},
                attributions_by_oid: {},
                profiles: {},
                pulls_by_login: {},
                pulls_limited: false,
                recent_pulls: [],
              });
            }
            if (u.startsWith("/api/plugin/github/activity-refresh") && method === "POST") {
              return makeResponse(200, {
                refresh: "not_due",
                activity: { state: "current", refreshing: false, revision: "act-1", releases: [] },
              });
            }
            if (u.startsWith("/api/plugin/github/activity")) {
              return makeResponse(200, {
                state: "stale",
                reason: null,
                freshness: "stale",
                refreshing: false,
                revision: "act-0",
                last_refresh: null,
                releases: [],
              });
            }
            if (u.startsWith("/api/plugin/github/releases-refresh") && method === "POST") {
              return makeResponse(200, {
                refresh: "not_due",
                releases: {
                  state: "current",
                  backing: "releases",
                  refreshing: false,
                  revision: "rel-1",
                  generation: "gen-1",
                  rows: [],
                  complete: true,
                },
              });
            }
            if (u.startsWith("/api/plugin/github/releases")) {
              return makeResponse(200, {
                state: "stale",
                reason: null,
                freshness: "stale",
                backing: "releases",
                refreshing: false,
                revision: "rel-0",
                generation: "gen-0",
                last_refresh: null,
                rows: [],
                complete: false,
                total_count: releasesTotal,
              });
            }
            throw new Error(`Unexpected Step 14b fetch ${method} ${u}`);
          } finally {
            inFlightFetches -= 1;
          }
        };
        const scenarioStore = storeApi.createObjectStore({
          getScope: () => ({
            revision: `rev-${rootKind}-${path}-${releasesTotal}-${metaRateLimitResetAt ?? "ok"}`,
            repository: isGithub ? "github.com/octo/demo" : "",
          }),
          now: () => clockNow,
          setTimeout(fn, delayMs) {
            const id = nextTimer;
            nextTimer += 1;
            storeTimers.set(id, { at: clockNow + delayMs, fn });
            return id;
          },
          clearTimeout: (id) => storeTimers.delete(id),
        });
        storeApi.registerPulseProjections(scenarioStore, {
          fetch: scenarioFetch,
          now: () => clockNow,
          gitPollIntervalMs: 5,
          metadataPollIntervalMs: 5,
        });
        const scenarioMb = Object.assign(Object.create(mb), {
          objects: scenarioStore,
          fileCatalog: {
            snapshot: () => ({ complete: true, files: [] }),
            subscribe: () => () => {},
          },
          whenIdle(fn) {
            let active = true;
            idleQueue.push(() => (active ? fn() : undefined));
            return () => {
              active = false;
            };
          },
        });
        const host = scenarioDoc.createElement("div");
        const handle = pulseMod.mountRepoPulsePanel(
          host,
          { path },
          { root: path === "", isGithub },
          scenarioMb,
          {},
        );
        const expectInitialIdle = rootKind !== "folder" && path === "";
        await waitForCondition(
          () =>
            inFlightFetches === 0 &&
            (!expectInitialIdle || idleQueue.length > 0) &&
            (!isGithub ||
              path !== "" ||
              scenarioStore.peekProjection({ name: "repo-metadata" }) !== undefined),
          `initial preload mount (${rootKind}/${path})`,
        );
        // Flush scheduled idle tasks (may schedule releases preload in a second wave).
        const flushIdle = async () => {
          for (let pass = 0; pass < 4 && idleQueue.length > 0; pass += 1) {
            for (const fn of idleQueue.splice(0)) {
              await fn();
            }
            await waitForCondition(() => inFlightFetches === 0, `idle pass ${pass} fetches`);
          }
          if (expectInitialIdle) {
            await waitForCondition(
              () => scenarioDoc.head.children.filter((el) => el.rel === "stylesheet").length === 3,
              `preloaded stylesheets (${rootKind}/${path})`,
            );
          }
        };
        await flushIdle();
        const githubPostsWhileHeld = reqs.filter(
          (r) => r.method === "POST" && r.url.includes("/api/plugin/github/"),
        ).length;
        if (budgetHoldUntil !== null) {
          // The hold's time comes: the store reads the metadata again, and the paint that
          // follows warms what the hold deferred.
          clockNow = budgetHoldUntil;
          for (const [id, timer] of [...storeTimers]) {
            if (timer.at <= clockNow) {
              storeTimers.delete(id);
              timer.fn();
            }
          }
          await waitForCondition(
            () =>
              inFlightFetches === 0 &&
              reqs.some(
                (r) => r.method === "POST" && r.url === "/api/plugin/github/activity-refresh",
              ) &&
              reqs.some(
                (r) => r.method === "POST" && r.url === "/api/plugin/github/releases-refresh",
              ),
            "warm-up after the metadata hold lifts",
          );
          await flushIdle();
        }
        const preloadedSheets = scenarioDoc.head.children
          .filter((el) => el.rel === "stylesheet")
          .map((el) => String(el.href).split("/").pop());
        handle.dispose();
        const warmedPulse30dChurn = reqs.some(
          (r) =>
            r.url.includes("/api/git/pulse") &&
            !r.url.includes("/commits") &&
            r.url.includes("window=30d") &&
            r.url.includes("include_churn=1"),
        );
        const warmedPulse30dCommits = reqs.some(
          (r) => r.url.includes("/api/git/pulse/commits") && r.url.includes("window=30d"),
        );
        const warmedUpdatesAll = reqs.some(
          (r) => r.url.startsWith("/api/updates") && r.url.includes("window=all"),
        );
        const warmedContributors = reqs.some((r) => r.url.startsWith("/api/git/contributors"));
        const warmedActivityAll = reqs.some(
          (r) => r.url.startsWith("/api/plugin/github/activity?") && r.url.includes("window=all"),
        );
        const warmedActivity30d = reqs.some(
          (r) => r.url.startsWith("/api/plugin/github/activity?") && r.url.includes("window=30d"),
        );
        if (expectInitialIdle) {
          assert.equal(warmedPulse30dCommits, true);
          assert.equal(warmedUpdatesAll, true);
          if (isGithub && metaRateLimitResetAt === null) {
            assert.equal(warmedActivityAll, true);
            assert.equal(warmedActivity30d, true);
          } else {
            assert.equal(warmedActivityAll, false);
            assert.equal(warmedActivity30d, false);
          }
        } else {
          assert.equal(warmedPulse30dCommits, false);
          assert.equal(warmedUpdatesAll, false);
          assert.equal(warmedActivityAll, false);
          assert.equal(warmedActivity30d, false);
        }
        return {
          preloadedSheets,
          warmedPulse30dChurn,
          warmedContributors,
          activityPostBody:
            reqs.find((r) => r.method === "POST" && r.url === "/api/plugin/github/activity-refresh")
              ?.body ?? null,
          releasesPostBody:
            reqs.find((r) => r.method === "POST" && r.url === "/api/plugin/github/releases-refresh")
              ?.body ?? null,
          githubRequestCount: reqs.filter((r) => r.url.includes("/api/plugin/github/")).length,
          ...(budgetHoldUntil === null ? {} : { githubPostsWhileHeld }),
        };
      }

      const ghManyReleases = await runPreloadScenario({
        rootKind: "git",
        path: "",
        isGithub: true,
        releasesTotal: 15,
      });
      const ghFewReleases = await runPreloadScenario({
        rootKind: "git",
        path: "",
        isGithub: true,
        releasesTotal: 7,
      });
      const futureResetIso = new Date(Date.now() + 600_000).toISOString();
      const ghRateLimited = await runPreloadScenario({
        rootKind: "git",
        path: "",
        isGithub: true,
        releasesTotal: 15,
        metaRateLimitResetAt: futureResetIso,
      });
      const ghBudgetHeld = await runPreloadScenario({
        rootKind: "git",
        path: "",
        isGithub: true,
        releasesTotal: 15,
        budgetHoldMs: 600_000,
      });
      const localGitRoot = await runPreloadScenario({
        rootKind: "git",
        path: "",
        isGithub: false,
        releasesTotal: 0,
      });
      const subfolderCheck = await runPreloadScenario({
        rootKind: "git",
        path: "src",
        isGithub: true,
        releasesTotal: 15,
      });
      const plainFolderCheck = await runPreloadScenario({
        rootKind: "folder",
        path: "",
        isGithub: false,
        releasesTotal: 0,
      });

      assert.deepEqual(ghManyReleases.preloadedSheets, [
        "pulse-tab.css",
        "activity.css",
        "contributors.css",
      ]);
      assert.equal(ghManyReleases.warmedPulse30dChurn, true);
      assert.equal(ghManyReleases.warmedContributors, true);
      assert.deepEqual(ghManyReleases.activityPostBody, { speculative: true });
      assert.deepEqual(ghManyReleases.releasesPostBody, { speculative: true });

      assert.deepEqual(ghFewReleases.activityPostBody, { speculative: true });
      assert.deepEqual(ghFewReleases.releasesPostBody, { speculative: true });

      // A5: active future rate_limited hold keeps idle GitHub activity/releases warming silent.
      assert.equal(ghRateLimited.activityPostBody, null);
      assert.equal(ghRateLimited.releasesPostBody, null);
      assert.equal(ghRateLimited.githubRequestCount, 2); // repo-metadata + contributors only

      // A hold at the idle moment defers the warm-up: once it lifts, the paint after the
      // metadata is read again warms Activity and the releases as an unheld root does.
      assert.equal(ghBudgetHeld.githubPostsWhileHeld, 0);
      assert.deepEqual(ghBudgetHeld.activityPostBody, { speculative: true });
      assert.deepEqual(ghBudgetHeld.releasesPostBody, { speculative: true });

      assert.equal(localGitRoot.warmedPulse30dChurn, true);
      assert.equal(localGitRoot.warmedContributors, true);
      assert.equal(localGitRoot.githubRequestCount, 0);

      assert.deepEqual(subfolderCheck.preloadedSheets, []);
      assert.equal(subfolderCheck.warmedPulse30dChurn, false);
      assert.equal(subfolderCheck.warmedContributors, false);
      assert.equal(subfolderCheck.activityPostBody, null);
      assert.equal(subfolderCheck.releasesPostBody, null);

      assert.deepEqual(plainFolderCheck.preloadedSheets, []);
      assert.equal(plainFolderCheck.warmedPulse30dChurn, false);
      assert.equal(plainFolderCheck.warmedContributors, false);
      assert.equal(plainFolderCheck.githubRequestCount, 0);

      steps.push({
        step: "mb-qdt9 decoupled Recent Activity, Overview loading preservation, and root idle preloading gates",
        recreatedOverviewLoading: pulseLoadingPreserved ? 0 : 1,
        updatesStartedWhilePulseIndexing,
        recentPaintedWhilePulseIndexing,
        ghManyReleases,
        ghFewReleases,
        ghRateLimited,
        ghBudgetHeld,
        localGitRoot,
        subfolderCheck,
        plainFolderCheck,
      });
    } finally {
      globalThis.document = prevDoc;
    }
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
