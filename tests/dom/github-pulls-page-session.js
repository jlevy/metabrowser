// Browserless session: the `/pulls` wide-row page (`builtin_plugins/github/pulls-page.js`),
// exercising `normalizePullRequestObject`, `describePullWideRow`, `paintPullWideRow`,
// `registerPullRequestObjects`, `createPullsCollectionSource`, and `mountPullsPage` over
// the real `mb.objects` store (`static/plugin-sdk-views.js`), `static/view-header.js`, and
// `static/object-list.js`.
//
// `node tests/dom/github-pulls-page-session.js` prints the record;
// `tests/test_github_pulls_page_session.py` holds it to its invariants.

const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

const turn = () => new Promise((resolve) => setImmediate(resolve));

function createDom() {
  let imgCreations = 0;
  function wrapElement(tag) {
    const el = new FakeElement(tag);
    el.ownerDocument = doc;
    el.tagName = String(tag).toUpperCase();
    el.appendChild = (child) => {
      el.adopt(child);
      return child;
    };
    el.removeChild = (child) => {
      el.drop(child);
      return child;
    };
    el.closest = (selector) => {
      for (let at = el; at; at = at.parentNode) {
        if (selector.startsWith("[") && selector.endsWith("]")) {
          const attr = selector.slice(1, -1);
          if (at.getAttribute?.(attr) !== null) {
            return at;
          }
        } else if (selector.startsWith("#")) {
          if (at.id === selector.slice(1)) {
            return at;
          }
        } else if (selector.startsWith(".")) {
          if (at.classList?.contains(selector.slice(1))) {
            return at;
          }
        }
      }
      return null;
    };
    el.cloneNode = () => wrapElement(tag);
    el.removeEventListener = (type, listener) => {
      if (el.listeners.get(type) === listener) {
        el.listeners.delete(type);
      }
    };
    el.getBoundingClientRect = () => ({ top: 0, bottom: 52, height: 52, width: 600 });
    return el;
  }
  const doc = {
    activeElement: null,
    defaultView: null,
    visibilityState: "visible",
    importNode(node) {
      return node.cloneNode ? node.cloneNode(true) : wrapElement("svg");
    },
    createElement(tag) {
      if (String(tag).toLowerCase() === "img") {
        imgCreations += 1;
      }
      return wrapElement(tag);
    },
    createElementNS(_ns, tag) {
      return wrapElement(tag);
    },
    createDocumentFragment() {
      return wrapElement("#fragment");
    },
    createTextNode(text) {
      return String(text);
    },
    get imgCreations() {
      return imgCreations;
    },
  };
  doc.body = doc.createElement("body");
  return doc;
}

function makePullObject(number, overrides = {}) {
  return {
    type: "pull-request",
    id: String(number),
    href: `/pull/${number}`,
    title: `feat: improve item ${number}`,
    updated_at: "2026-12-19T12:00:00Z",
    actor: {
      name: "ada",
      login: "ada",
      avatar_url: "https://avatars.githubusercontent.com/u/1?v=4",
      is_bot: false,
      contributor_id: "gh:ada",
    },
    number,
    state: "open",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    merged_at: null,
    base: { ref: "main", sha: null, repository: null },
    head: { ref: `feat/item-${number}`, sha: "a".repeat(40), repository: "octo/demo" },
    labels: [{ name: "bug", color: null, description: null }],
    ...overrides,
  };
}

function collectByClass(root, className) {
  const out = [];
  const walk = (node) => {
    if (!node || typeof node === "string") {
      return;
    }
    if (node.classList?.contains(className)) {
      out.push(node);
    }
    for (const child of node.childNodes ?? []) {
      walk(child);
    }
  };
  walk(root);
  return out;
}

function collectByTag(root, tagName) {
  const wanted = tagName.toUpperCase();
  const out = [];
  const walk = (node) => {
    if (!node || typeof node === "string") {
      return;
    }
    if (String(node.tagName ?? "").toUpperCase() === wanted) {
      out.push(node);
    }
    for (const child of node.childNodes ?? []) {
      walk(child);
    }
  };
  walk(root);
  return out;
}

async function main() {
  const doc = createDom();
  const listMod = await import(pathToFileURL(path.join(staticDir, "object-list.js")).href);
  const sandbox = createSdkSandbox({
    AbortSignal,
    performance,
    document: doc,
    METABROWSER_REPOSITORY_CONTEXT: { host: "github.com", owner: "octo", name: "demo" },
  });
  vm.runInContext(fs.readFileSync(path.join(staticDir, "view-header.js"), "utf8"), sandbox, {
    filename: path.join(staticDir, "view-header.js"),
  });

  // Wire host globals so ES modules in builtin_plugins/github read the real SDK + fake DOM.
  global.document = doc;
  global.window = sandbox;
  global.DOMParser = class {
    parseFromString() {
      return {
        body: { firstElementChild: doc.createElement("svg") },
        documentElement: doc.createElement("svg"),
      };
    }
  };
  sandbox.DOMParser = global.DOMParser;
  sandbox.document = doc;
  sandbox.metabrowser.ensureModule = async (name) => {
    if (name === "object-list") {
      return listMod;
    }
    throw new Error(`unexpected module ${name}`);
  };
  sandbox.metabrowser.ensureAsset = async () => {};
  sandbox.metabrowser.mountCounterpart = async (slot, page) => {
    const link = doc.createElement("a");
    link.className = "counterpart";
    link.setAttribute("data-page", page);
    link.textContent = "View on GitHub";
    slot.replaceChildren(link);
    return link;
  };
  const opened = [];
  sandbox.metabrowser.navigation = {
    open(target) {
      opened.push(target.path);
      return Promise.resolve();
    },
  };
  global.fetch = async (url) => {
    const route = String(url);
    if (route.startsWith("/api/plugin/github/labels")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          labels: [{ name: "bug", color: "d73a4a", description: "Something broken" }],
        }),
      };
    }
    if (route.startsWith("/api/plugin/github/pulls?")) {
      const params = new URL(route, "http://localhost").searchParams;
      const state = params.get("state") ?? "open";
      const rows =
        state === "closed"
          ? [
              makePullObject(9, {
                state: "merged",
                merged_at: "2026-12-18T11:00:00Z",
                closed_at: "2026-12-18T11:00:00Z",
                title: "fix: ship merged row",
              }),
            ]
          : [
              makePullObject(42),
              makePullObject(41, {
                state: "draft",
                title: "docs: fork draft",
                head: { ref: "patch-1", sha: "b".repeat(40), repository: "forker/demo" },
                actor: null,
                labels: [],
              }),
            ];
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"etag-pulls-1"' },
        json: async () => ({
          state: "current",
          reason: null,
          source: "https://github.com/octo/demo",
          list: state,
          fetched_at: "2026-12-19T12:00:00Z",
          checked_at: null,
          reader: "gh:ada",
          fresh_for_s: 60,
          probe_every_s: null,
          refreshing: false,
          last_refresh: {
            outcome: "succeeded",
            message: null,
            reset_at: null,
            at: "2026-12-19T12:00:00Z",
          },
          total: rows.length,
          repository_total: 3,
          filter_totals: { open: 2, closed: 1, all: 3 },
          count_at: "2026-12-19T12:00:00Z",
          catalog_fetched: 3,
          generation: "g1",
          fetched: rows.length,
          complete: true,
          truncated: false,
          limit: 100,
          next_after: null,
          rows,
        }),
      };
    }
    if (route.startsWith("/api/plugin/github/pulls-refresh")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          refresh: "not_due",
          pulls: null,
          status_scan: "not_due",
          status_scan_at: null,
        }),
      };
    }
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({ rows: [] }),
    };
  };
  sandbox.fetch = global.fetch;

  const pageMod = await import(pathToFileURL(path.join(githubDir, "pulls-page.js")).href);
  const steps = [];

  // 1. Strict `normalizePullRequestObject` boundary.
  {
    const valid = pageMod.normalizePullRequestObject(makePullObject(42));
    const rejected = [];
    for (const [label, bad] of [
      ["non-integer number", { ...makePullObject(1), number: "1" }],
      ["invalid state", { ...makePullObject(1), state: "reopened" }],
      ["missing base.ref", { ...makePullObject(1), base: {} }],
      ["non-array labels", { ...makePullObject(1), labels: "bug" }],
    ]) {
      try {
        pageMod.normalizePullRequestObject(bad);
      } catch (error) {
        rejected.push({ label, error: error.name });
      }
    }
    steps.push({
      step: "strict pull-request normalizer",
      acceptedNumber: valid.number,
      rejected,
    });
  }

  // 2. Pure `describePullWideRow` projections (same repo, fork, labels, facets, ghost, compact).
  {
    const labelMap = new Map([
      ["bug", { name: "bug", color: "d73a4a", description: "Something broken" }],
    ]);
    const sameRepo = pageMod.describePullWideRow(
      {
        ...makePullObject(42),
        changes: { files: 3, additions: 24, deletions: 5, exact: true },
        readiness: { verdict: "ready", tone: "ok", label: "Ready to merge" },
      },
      { density: "default", state: { repoName: "octo/demo", labels: labelMap } },
    );
    const forkDraft = pageMod.describePullWideRow(
      makePullObject(41, {
        state: "draft",
        actor: null,
        head: { ref: "patch-1", sha: "b".repeat(40), repository: "forker/demo" },
        labels: [],
      }),
      { density: "compact", state: { repoName: "octo/demo", labels: labelMap } },
    );
    steps.push({
      step: "pure describePullWideRow projections",
      sameRepo: {
        number: sameRepo.number,
        state: sameRepo.state,
        headLabel: sameRepo.headLabel,
        baseLabel: sameRepo.baseLabel,
        labelColor: sameRepo.labels[0]?.color,
        labelTip: sameRepo.labels[0]?.tip,
        changes: sameRepo.changes,
        readiness: sameRepo.readiness,
        contributorId: sameRepo.author.contributorId,
      },
      forkDraft: {
        number: forkDraft.number,
        state: forkDraft.state,
        authorName: forkDraft.author.name,
        headLabel: forkDraft.headLabel,
        baseLabel: forkDraft.baseLabel,
        density: forkDraft.density,
      },
    });
  }

  // 3. Full `/pulls` mount, SDK header frame, wide rows, atomic facet arrivals preserving avatar `<img>`, filter switch, and disposal.
  {
    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const handle = pageMod.mountPullsPage(container, {}, sandbox.metabrowser);
    for (let i = 0; i < 12; i += 1) {
      await turn();
    }

    const headerTitle = collectByClass(container, "view-header-title")[0]?.textContent ?? null;
    const counterpartPage = collectByClass(container, "counterpart")[0]?.dataset?.page ?? null;
    const initialRowNumbers = collectByClass(container, "github-pull-wide-number").map(
      (n) => n.textContent,
    );
    const row42 = collectByClass(container, "mb-object-item").find(
      (n) => n.dataset?.objectId === "42",
    );
    const avatarBefore = collectByTag(row42, "img")[0] ?? null;
    const imgsBeforeFacets = doc.imgCreations;

    // Publish atomic `changes` and `readiness` facets into `mb.objects` independently.
    const stored42 = sandbox.metabrowser.objects.get({ type: "pull-request", id: "42" });
    sandbox.metabrowser.objects.put(stored42, {
      facetsOnly: true,
      facets: { changes: { files: 4, additions: 31, deletions: 7, exact: true } },
      facetRevisions: { changes: "a".repeat(40) + ":g1" },
    });
    sandbox.metabrowser.objects.put(stored42, {
      facetsOnly: true,
      facets: { readiness: { verdict: "ready", tone: "ok", label: "Ready to merge" } },
      facetRevisions: { readiness: "a".repeat(40) + ":open:ready" },
    });
    await turn();

    const avatarAfter = collectByTag(row42, "img")[0] ?? null;
    const imgCreationsDeltaAfterFacets = doc.imgCreations - imgsBeforeFacets;
    const changesText = collectByClass(row42, "github-pull-wide-changes")[0]?.textContent ?? "";
    const readinessVerdict =
      collectByClass(row42, "github-pull-readiness-icon")[0]?.dataset?.verdict ?? null;

    // Switch filter tab to Closed and verify the list updates cleanly.
    const closedTab = collectByClass(container, "tab-btn").find(
      (n) => n.dataset?.pullsFilter === "closed",
    );
    closedTab.listeners.get("click")?.({ type: "click", target: closedTab });
    for (let i = 0; i < 12; i += 1) {
      await turn();
    }
    const closedRowNumbers = collectByClass(container, "github-pull-wide-number").map(
      (n) => n.textContent,
    );

    handle.dispose();
    steps.push({
      step: "/pulls wide-row page mount, live facets preserving avatar <img>, filter tabs, and disposal",
      headerTitle,
      counterpartPage,
      initialRowNumbers,
      avatarPreserved: avatarBefore !== null && avatarBefore === avatarAfter,
      imgCreationsDeltaAfterFacets,
      changesText,
      readinessVerdict,
      closedRowNumbers,
      emptyAfterDispose: container.childNodes.length === 0,
    });
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
