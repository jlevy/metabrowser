// Browserless session: root view-header repository standing (`RP-3 = A`),
// shared `mb.objects` projections (`"git-pulse"` and `"repo-metadata"`),
// deterministic panel ordering (`overview-registry.js`), and the `Repository Pulse`
// Overview panel (`RP-1 = B`, `repo-pulse-panel.js`) on exact production sources.
//
// `node tests/dom/repo-pulse-session.js` prints one JSON record;
// `tests/test_repo_pulse_session.py` holds it to invariants and
// `tests/golden/cli-ui-repo-pulse.tryscript.md` pins the transcript.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");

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
const registryFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/overview-registry.js",
);
const pulsePanelFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js",
);

function createMiniDocument(rootKind = "git") {
  /** @param {string} tag */
  const createElement = (tag) => {
    const attrs = new Map();
    const classes = new Set();
    const listeners = new Map();
    const styleProps = new Map();
    /** @type {any} */
    const node = {
      nodeType: 1,
      tagName: String(tag).toUpperCase(),
      ownerDocument: null,
      parentNode: null,
      childNodes: [],
      hidden: false,
      isConnected: true,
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
      closest() {
        return null;
      },
      querySelector(selector) {
        const all = node.querySelectorAll(selector);
        return all[0] ?? null;
      },
      querySelectorAll(selector) {
        const results = [];
        const clsMatch = /^\.([a-zA-Z0-9_-]+)$/.exec(selector);
        const tagMatch = /^[a-zA-Z]+$/.exec(selector);
        const walk = (el) => {
          for (const child of el.childNodes) {
            if (child?.nodeType !== 1) {
              continue;
            }
            if (clsMatch && child.classList.contains(clsMatch[1])) {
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
  const pulseMod = await import(pathToFileURL(pulsePanelFile).href);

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
    const pendingCi = vh.describeRepoStanding(
      {
        state: "current",
        repository: {
          standing: {
            stars: 5,
            forks: 1,
            watchers: 1,
            visibility: "public",
            is_private: false,
            is_archived: false,
            is_template: false,
            is_fork: false,
            default_branch_ci_state: "PENDING",
          },
        },
      },
      githubCtx,
      { formatInteger: mb.formatInteger },
    );

    const pendingCold = vh.describeRepoStanding(
      {
        state: "absent",
        reason: "not_cached",
        refreshing: false,
        last_refresh: null,
        repository: null,
      },
      githubCtx,
    );
    const quietSignedOut = vh.describeRepoStanding(
      {
        state: "absent",
        reason: "not_logged_in",
        refreshing: false,
        last_refresh: { outcome: "not_logged_in" },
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
        latestReleaseTag: readyDesc.latestRelease?.tagName,
        ci: readyDesc.ci,
      },
      unsafeAndFailure: {
        forkUrl: unsafeAndFailure.forkParent?.url,
        releaseHref: unsafeAndFailure.latestRelease?.href,
        licenseLabel: unsafeAndFailure.license?.label,
        licenseSpdx: unsafeAndFailure.license?.spdxId,
        ci: unsafeAndFailure.ci,
        singularStar: unsafeAndFailure.counters[0]?.label,
      },
      pendingCiTone: pendingCi.ci?.tone,
      provisionalModes: {
        pendingCold: pendingCold.mode,
        pendingCounters: pendingCold.counters.length,
        quietSignedOut: quietSignedOut.mode,
        quietCounters: quietSignedOut.counters.length,
        hiddenLocal: hiddenLocal.mode,
      },
      renderedContainsSvgAndSummaryNumber:
        renderedHtml.includes("<svg") &&
        renderedHtml.includes("summary-number") &&
        renderedHtml.includes("12.4k") &&
        renderedHtml.includes("v1.2.0"),
    });
  }

  // ── Step 2: Deterministic panel ordering & pure describeRepoPulse ─────────
  {
    const ordered = [
      { id: "folder.readme", placement: "content" },
      { id: "folder.file-overview", placement: "summary" },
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
        reason: "failed",
        refreshing: false,
        last_refresh: { outcome: "failed", message: "Network offline" },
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
        last_refresh: { outcome: "not_logged_in" },
      },
      null,
      { isGithub: true, formatInteger: mb.formatInteger },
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
        counts: githubDesc.counts.map((c) => `${c.kind}:${c.count}:${c.href ?? "none"}`),
        recentKinds: githubDesc.recentActivity.rows.map((r) => `${r.kind}:${r.href}`),
      },
      failureNotice: {
        showNotice: failedMetaDesc.metadataStatus.showNotice,
        severity: failedMetaDesc.metadataStatus.severity,
        actionLabel: failedMetaDesc.metadataStatus.actionLabel,
      },
      signedOutNotice: signedOutMetaDesc.metadataStatus.showNotice,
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
      if (url.startsWith("/api/git/pulse")) {
        const body = pulseResponses[Math.min(pulsePollIndex, pulseResponses.length - 1)];
        pulsePollIndex += 1;
        return makeResponse(200, body);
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

    // Wait for background polling of both git-pulse (indexing -> ready) and repo-metadata (absent -> POST -> rev1).
    await new Promise((r) => setTimeout(r, 60));
    await turn();

    const standingTextBefore = standingEl.textContent;
    const avatarImgsBefore = panelContainer.querySelectorAll("img");
    assert.equal(avatarImgsBefore.length, 1, "expected 1 contributor avatar image");
    const avatarImgRefBefore = avatarImgsBefore[0];
    const notificationsAtRev1 = repoNotifications;

    // Explicit refresh returning the SAME metadata revision: idempotent (0 new repo notifications!).
    await panelHandle.refresh();
    await turn();
    const notificationsAfterSameRev = repoNotifications;

    // Second refresh returning rev2 (stars 12.5k) and pulse g-ready-2 (11 commits, same avatar URL):
    // updates text while preserving exact avatar <img> DOM identity!
    await panelHandle.refresh();
    await turn();
    const avatarImgsAfter = panelContainer.querySelectorAll("img");
    const avatarPreserved =
      avatarImgsAfter.length === 1 && avatarImgsAfter[0] === avatarImgRefBefore;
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

    // Plain folder & subfolder resolve() returns null with ZERO requests.
    const requestCountBeforePlain = requests.length;
    const panelSpec = pulseMod.createRepoPulsePanel(panelMb);
    const subfolderResolved = panelSpec.resolve({ path: "src" });
    doc.setRootKind("folder");
    const plainFolderResolved = panelSpec.resolve({ path: "" });
    const plainFolderExtraRequests = requests.length - requestCountBeforePlain;

    unsubRepo();
    standingHandle.dispose();
    panelHandle.dispose();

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

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
