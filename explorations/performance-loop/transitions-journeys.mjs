// Journeys and readiness predicates for the transition-navigation/v1 scenario.
//
// Every subject is named by identity (a path, a full commit ID, a pull request number),
// never by list position. The Commits list follows the corpus's own refs, which a
// standalone clone keeps still, and the Pulls list follows GitHub, which moves: newer pull
// requests push the merged subjects down the Closed list. A list row that is not mounted
// is scrolled to before the clock starts, and where each subject sat is recorded. A
// subject that cannot be found refuses the run rather than measuring a neighbor.
import { Refusal, sleep } from "./transitions-recorder.mjs";

const J = JSON.stringify;

export const SUBJECTS = {
  landing: "README.md",
  files: {
    markdown_small: "README.md",
    markdown_large: "docs/design-system.md",
    markdown_mid: "docs/metabrowser-architecture.md",
    markdown_hover: "docs/dev-workflow.md",
    source_large: "src/metabrowser/static/app.js",
    source_small: "pyproject.toml",
    json: "package-lock.json",
    diff: "tests/manual-fixtures/syntax-layouts.diff",
    image: "images/metabrowser-overview.jpg",
    binary: "tests/manual-fixtures/opaque.bin",
  },
  // Folders opened before the file clicks so every subject row is on screen.
  filesExpand: [
    "docs",
    "images",
    "src",
    "src/metabrowser",
    "src/metabrowser/static",
    "tests",
    "tests/manual-fixtures",
  ],
  keyboardStart: "CHANGELOG.md",
  keyboardDown: ["CLAUDE.md", "CONTRIBUTING.md", "LICENSE"],
  keyboardUp: ["CONTRIBUTING.md", "CLAUDE.md"],
  viewsMarkdown: "README.md",
  viewsJson: "package-lock.json",
  viewsFolder: "docs",
  mainTabsFile: "docs/metabrowser-architecture.md",
  mainTabsCommit: "3669a358eb15743e45e004961f35f4cf4dae0003",
  mainTabsPull: 353,
  commits: {
    cold: [
      "3669a358eb15743e45e004961f35f4cf4dae0003",
      "5136540f2ea228029b3454b7ba522718094a6eec",
      "083af6f8bdfb5c18cd870d173d706a12d3baf2f0",
    ],
    hover: "dbfd82b9407a6264405ded1e3f4b0e864fe1fc9b",
  },
  // Merged pull requests, listed under the Closed filter by number.
  pulls: { first: 353, second: 351, third: 349, fourth: 348 },
  tree: ["docs", "src", "src/metabrowser"],
  // A query that returns both files and pull requests; the files answer first.
  paletteQuery: "arch",
  // Six rows below CHANGELOG.md in the root listing.
  skimStart: "CHANGELOG.md",
  skimTarget: "README.md",
  // Three folders down, all collapsed in a fresh profile.
  revealFile: "src/metabrowser/static/formatters.js",
  // The dwell sweep (H94, revision 6): a hover of each registered length over a cold
  // Markdown file of 23 to 32 KB, then a click. Each length has its own subject, since a
  // second visit would not be cold, so within one build the curve also carries the
  // subjects' differences; a round compares each length across builds. The sizes are not
  // in step with the lengths.
  dwell: {
    ms: [0, 100, 200, 450],
    files: [
      "docs/dev-e2e-testing.md",
      "docs/arch-web-performance.md",
      "docs/reference-plugin-github.md",
      "docs/arch-large-content-rendering.md",
    ],
  },
};

// ---------------------------------------------------------------------------
// In-page predicates. `ready` sources are `() => boolean`, evaluated in every frame after
// its layout; `converged` sources are `() => string`, "" when everything agrees.
//
// A ready predicate names the exact subject on the surface the reader is looking at: the
// route, the active main tab, and a rendered surface, so a surface kept mounted but hidden
// (a retained file or commit view under another main tab) cannot satisfy it. It must be
// false before the input; the recorder refuses a transition whose predicate already holds.

const ACTIVE_HOST = '#preview-pane > .preview-surface-host[data-surface-state="active"]';
const activeRoot = (paneExpr) =>
  `(${paneExpr}?.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') || ${paneExpr})`;

const fileRow = (p) => `#tab-files .tree-item[data-path=${J(p)}]`;
const folderRow = (p) => `#tab-files .tree-item.tree-folder[data-path=${J(p)}]`;
const navTab = (id) => `.nav-tab-bar .tab-btn[data-tab="${id}"]`;
const viewTab = (v) =>
  `${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="${v}"], #preview-pane > .tab-bar > .tab-btn[data-tab="${v}"]`;
const commitRow = (rev) => `#tab-git .git-graph-row[data-revision="${rev}"]`;
const pullRow = (n) => `#tab-pulls a.github-pulls-row[data-number="${n}"]`;
const pullTab = (n, tab) => {
  const suffix = `.pull-request-host .tab-bar a.tab-btn[href="/pull/${n}${tab ? `/${tab}` : ""}"]`;
  return `${ACTIVE_HOST} > ${suffix}, #preview-pane > ${suffix}`;
};

const activeNav = `(document.querySelector(".nav-tab-bar .tab-btn.active") || {}).dataset?.tab`;
const fileRoute = (p, folder) => `/view/${p}${folder ? "/" : ""}`;
const onRoute = (route) => `decodeURIComponent(location.pathname) === ${J(route)}`;

const fileReady = (p, folder = false) => `() => {
  if (!(${onRoute(fileRoute(p, folder))}) || ${activeNav} !== "files") { return false; }
  const pane = document.getElementById("preview-pane");
  if (!pane || pane.dataset.renderedPath !== ${J(p)} || !window.__tr.rendered(pane)) { return false; }
  const root = ${activeRoot("pane")};
  const a = root.querySelector(':scope > [data-active-view="true"]');
  return !!a && window.__tr.rendered(a) && !window.__tr.hasPlaceholder(a) && window.__tr.hasUseful(a);
}`;

const fileConverged = (p, folder = false) => `() => {
  const issues = [];
  const pane = document.getElementById("preview-pane");
  if (!(${fileReady(p, folder)})()) { issues.push("content not ready"); }
  if (pane.classList.contains("preview-navigation-pending")) { issues.push("pending"); }
  const route = decodeURIComponent(location.pathname);
  const want = "/view/" + ${J(p)} + (${folder} ? "/" : "");
  if (route !== want) { issues.push("route " + route); }
  const selected = Array.from(document.querySelectorAll("#tab-files .tree-item.selected")).map((r) => r.dataset.path);
  if (selected.length !== 1 || selected[0] !== ${J(p)}) { issues.push("selected " + selected.join(",")); }
  if (${activeNav} !== "files") { issues.push("main tab " + ${activeNav}); }
  const activeHosts = pane.querySelectorAll(':scope > .preview-surface-host[data-surface-state="active"]').length;
  if (activeHosts > 1) { issues.push("active hosts " + activeHosts); }
  const root = ${activeRoot("pane")};
  const owners = root.querySelectorAll(':scope > [data-active-view="true"]').length;
  if (owners !== 1) { issues.push("active views " + owners); }
  if (pane.querySelector(':scope > .preview-file-stage, :scope > .preview-surface-host[data-surface-state="staged"]')) { issues.push("a staged surface remains"); }
  return issues.join("; ");
}`;

const viewReady = (v, p, folder) => `() => {
  if (!(${onRoute(fileRoute(p, folder))}) || ${activeNav} !== "files") { return false; }
  const pane = document.getElementById("preview-pane");
  if (!pane || pane.dataset.renderedPath !== ${J(p)}) { return false; }
  const root = ${activeRoot("pane")};
  const a = root.querySelector(':scope > [data-tab-content="${v}"]');
  if (!a || a.dataset.activeView !== "true" || !window.__tr.rendered(a)) { return false; }
  return !window.__tr.hasPlaceholder(a) && window.__tr.hasUseful(a);
}`;

const viewConverged = (v, p, folder) => `() => {
  const issues = [];
  const pane = document.getElementById("preview-pane");
  if (!(${viewReady(v, p, folder)})()) { issues.push("view not ready"); }
  if (pane.dataset.renderedPath !== ${J(p)}) { issues.push("rendered " + pane.dataset.renderedPath); }
  const btn = document.querySelector(${J(viewTab(v))});
  if (!btn || !btn.classList.contains("active")) { issues.push("tab button not active"); }
  const root = ${activeRoot("pane")};
  const shown = Array.from(root.querySelectorAll(":scope > [data-tab-content]")).filter((c) => getComputedStyle(c).display !== "none").map((c) => c.dataset.tabContent);
  if (shown.length !== 1 || shown[0] !== ${J(v)}) { issues.push("shown views " + shown.join(",")); }
  return issues.join("; ");
}`;

// A main tab with nothing selected: its list is the subject and the preview shows the
// tab's prompt by design.
const listReady = (tab, rowSelector, promptSelector, ignored = null) => `() => {
  const panel = document.querySelector('#tree-content > [data-tab-content="${tab}"]');
  if (!panel || !window.__tr.rendered(panel)) { return false; }
  if (panel.querySelectorAll(${J(rowSelector)}).length === 0 || !window.__tr.hasUseful(panel)) { return false; }
  if (${activeNav} !== ${J(tab)}) { return false; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const prompt = root && root.querySelector(${J(promptSelector)});
  return !!prompt && window.__tr.rendered(prompt) && !window.__tr.hasPlaceholder(panel, ${J(ignored)});
}`;

// A main tab's list on screen, whatever the preview shows.
const listShown = (tab, rowSelector) => `() => {
  const panel = document.querySelector('#tree-content > [data-tab-content="${tab}"]');
  if (!panel || !window.__tr.rendered(panel)) { return false; }
  if (panel.querySelectorAll(${J(rowSelector)}).length === 0 || !window.__tr.hasUseful(panel)) { return false; }
  return ${activeNav} === ${J(tab)} && !window.__tr.hasPlaceholder(panel);
}`;

const listConverged = (
  tab,
  rowSelector,
  promptSelector,
  subjectSelector,
  ignored = null,
) => `() => {
  const issues = [];
  if (!(${listReady(tab, rowSelector, promptSelector, ignored)})()) { issues.push("list or prompt not shown"); }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  if (root && root.querySelector(${J(subjectSelector)})) { issues.push("a subject is still mounted"); }
  return issues.join("; ");
}`;

const commitReady = (rev) => `() => {
  if (location.pathname !== "/commit/" + ${J(rev)} || ${activeNav} !== "git") { return false; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const v = root && root.querySelector(":scope > .git-commit-stage > .git-commit-view");
  if (!v || v.dataset.revision !== ${J(rev)} || !window.__tr.rendered(v)) { return false; }
  // The commit's view is on screen, and its diff is mounted and laid out with content; a
  // long message can push the diff below the fold, so the diff need not be on screen.
  const diff = v.querySelector(".git-commit-diff");
  if (!diff || diff.childElementCount === 0 || !window.__tr.rendered(diff)) { return false; }
  const text = document.createTreeWalker(diff, NodeFilter.SHOW_TEXT);
  let filled = false;
  for (let n = text.nextNode(); n && !filled; n = text.nextNode()) { filled = n.nodeValue.trim() !== ""; }
  return filled && !window.__tr.hasPlaceholder(v) && window.__tr.hasUseful(v);
}`;

const commitConverged = (rev) => `() => {
  const issues = [];
  if (!(${commitReady(rev)})()) { issues.push("commit not ready"); }
  if (location.pathname !== "/commit/" + ${J(rev)}) { issues.push("route " + location.pathname); }
  const selected = Array.from(document.querySelectorAll("#tab-git .git-graph-row.selected")).map((r) => r.dataset.revision);
  if (selected.length !== 1 || selected[0] !== ${J(rev)}) { issues.push("selected " + selected.join(",").slice(0, 60)); }
  if (${activeNav} !== "git") { issues.push("main tab " + ${activeNav}); }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const commitViews = root ? root.querySelectorAll(".git-commit-view").length : 0;
  if (commitViews !== 1) { issues.push("commit views " + commitViews); }
  return issues.join("; ");
}`;

const pullPath = (n, tab) => `/pull/${n}${tab ? `/${tab}` : ""}`;

const activePullView = (n, tab) => `() => {
  if (location.pathname !== ${J(pullPath(n, tab))} || ${activeNav} !== "pulls") { return null; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const host = root && root.querySelector(":scope > .pull-request-host");
  if (!host || host.dataset.corePreview !== "false" || !window.__tr.rendered(host)) { return null; }
  const title = host.querySelector(".github-pull-title");
  if (!title || !/#${n}\\b/.test(title.textContent || "")) { return null; }
  const active = host.querySelector(".tab-bar .tab-btn.active");
  if (!active || active.getAttribute("href") !== ${J(pullPath(n, tab))}) { return null; }
  const body = host.querySelector(":scope > .github-pull-body");
  return body?.childElementCount ? { host, body } : null;
}`;

const pullReady = (n, tab = "") => `() => {
  const view = (${activePullView(n, tab)})();
  if (!view) { return false; }
  const { host, body } = view;
  if (${J(tab)} === "files" && !body.querySelector(".diff-root section.diff-file")) { return false; }
  if (${J(tab)} === "checks" && !body.querySelector(".github-pull-section")) { return false; }
  return !window.__tr.hasPlaceholder(host) && window.__tr.hasUseful(body);
}`;

const pullConverged = (n, tab = "") => `() => {
  const issues = [];
  if (!(${pullReady(n, tab)})()) { issues.push("pull request not ready"); }
  const pane = document.getElementById("preview-pane");
  if (pane.classList.contains("preview-navigation-pending")) { issues.push("pending"); }
  const root = ${activeRoot("pane")};
  const hosts = root ? root.querySelectorAll(":scope > .pull-request-host").length : 0;
  if (hosts !== 1) { issues.push("hosts " + hosts); }
  if (${activeNav} !== "pulls") { issues.push("main tab " + ${activeNav}); }
  const selected = Array.from(document.querySelectorAll("#tab-pulls a.github-pulls-row.selected")).map((r) => r.dataset.number);
  if (selected.length !== 1 || selected[0] !== ${J(String(n))}) { issues.push("selected " + selected.join(",")); }
  return issues.join("; ");
}`;

const folderExpandedReady = (p, expanded) => `() => {
  const row = document.querySelector(${J(folderRow(p))});
  if (!row) { return false; }
  if (${expanded}) {
    const kids = row.getAttribute("aria-owns") ? document.getElementById(row.getAttribute("aria-owns")) : row.nextElementSibling;
    if (row.getAttribute("aria-expanded") !== "true" || !kids || kids.classList.contains("tree-children-collapsed") || kids.querySelectorAll(":scope > .tree-item").length === 0) { return false; }
  } else if (row.getAttribute("aria-expanded") === "true") {
    return false;
  }
  return (${fileReady(p, true)})();
}`;

const folderConverged = (p, expanded) => `() => {
  const issues = [];
  if (!(${folderExpandedReady(p, expanded)})()) { issues.push("folder state or Overview not ready"); }
  const rest = (${fileConverged(p, true)})();
  if (rest) { issues.push(rest); }
  return issues.join("; ");
}`;

// Milestones (in-page `() => boolean` sources), timed like painted ready.
const shellToolsReady = `() => document.documentElement.dataset.shellToolsReady === "true"`;
// The Markdown view is shown and KPress's document stylesheets have loaded.
const styledMarkdown = (p) => `() => {
  if (!(${fileReady(p)})()) { return false; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const a = root && root.querySelector(':scope > [data-active-view="true"]');
  if (!a || !a.classList.contains("metabrowser-kpress-host")) { return false; }
  const links = Array.from(document.querySelectorAll('link[rel="stylesheet"][href*="/kpress-static/"]'));
  return ["/css/document.css", "/css/components.css", "/css/syntax.css"].every((n) => links.some((l) => l.href.includes(n) && l.sheet !== null));
}`;
// A source view's syntax highlighting complete (H101, revision 6), apart from painted
// ready: the file is shown, every code block the shell highlights (`pre code` that is not
// `.no-highlight`) carries highlight.js's own `hljs` mark, which it sets as it writes the
// token markup, and the view holds a token span. A build that highlights another way must
// set the same mark, or the milestone never arrives and compare names the gap. The cheap
// tests run first, since the recorder evaluates this in every frame until it holds.
const sourceHighlighted = (p) => `() => {
  if (!(${onRoute(fileRoute(p, false))})) { return false; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const a = pane && pane.dataset.renderedPath === ${J(p)} && root && root.querySelector(':scope > [data-active-view="true"]');
  if (!a) { return false; }
  const codes = a.querySelectorAll("pre code:not(.no-highlight)");
  if (codes.length === 0) { return false; }
  for (const c of codes) { if (!c.classList.contains("hljs")) { return false; } }
  return !!a.querySelector('pre code.hljs [class^="hljs-"]') && (${fileReady(p)})();
}`;
const onScreen = `(el) => { if (!el) { return false; } const r = el.getBoundingClientRect(); return r.height > 0 && r.bottom > 0 && r.top < innerHeight; }`;
const pullHost = (n) => `(() => {
  if (!location.pathname.startsWith("/pull/${n}")) { return null; }
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const host = root && root.querySelector(":scope > .pull-request-host");
  const title = host && host.querySelector(".github-pull-title");
  return title && /#${n}\\b/.test(title.textContent || "") ? host : null;
})()`;
const prHeader = (n) =>
  `() => { const host = ${pullHost(n)}; return !!host && (${onScreen})(host.querySelector(".github-pull-title")); }`;
// The description on screen in any form, and in its final form: rendered Markdown, or
// the empty-description note, with no plain-text placeholder left.
const prDescription = (n, final) => `() => {
  const host = ${pullHost(n)};
  const body = host && host.querySelector('.github-pull-text[data-part="body"]');
  if (!(${onScreen})(body)) { return false; }
  return !${final} || (!body.querySelector(":scope > .github-pull-plain") && !!body.querySelector(":scope > .metabrowser-kpress-host, :scope > .github-pull-empty"));
}`;
// A file card can be ready before its source hydrates. Look for visible hunk text
// on the active Changes page of the named pull request.
const prChangesHunk = (n) => `() => {
  const view = (${activePullView(n, "files")})();
  if (!view) { return false; }
  const lines = view.body.querySelectorAll(".diff-root section.diff-file .diff-hunk .diff-line-text");
  for (const line of lines) {
    if ((${onScreen})(line) && window.__tr.hasUseful(line)) { return true; }
  }
  return false;
}`;
const pullMilestones = (n, tab, changesHunks) =>
  tab
    ? {
        prHeader: prHeader(n),
        ...(tab === "files" && changesHunks ? { prChangesHunk: prChangesHunk(n) } : {}),
      }
    : {
        prHeader: prHeader(n),
        prDescriptionShown: prDescription(n, false),
        prDescriptionFinal: prDescription(n, true),
      };
const landingMilestones = (p) => ({
  shellToolsReady,
  styledMarkdown: styledMarkdown(p),
});

const escapeRe = (s) => s.replace(/[.*+?^$()|[\]\\{}]/g, "\\$&");
const fileRequest = (p) => `^/api/file\\?path=${escapeRe(encodeURIComponent(p))}(&|$)`;
const pullRequest = (n) => `^/api/plugin/github/pull\\?number=${n}(&|$)`;
// The first-parent comparison and the commit detail, each requested once when cold.
const commitRequest = (rev) => [
  `^/api/plugin/diff/comparison\\?revision=${rev}(&|$)`,
  `^/api/git/commit/${rev}($|\\?)`,
];

// ---------------------------------------------------------------------------
// Journey plumbing.

/**
 * Wrap a driver so each measurement lands in `rows` with its journey name. A refused
 * transition stops the journey (the run is invalid from that point) unless
 * `options.keepGoing`, which a diagnostic run sets to see every refusal.
 * `options.newestCommit` is the head of the server's git log, the commit a switch to
 * Commits lands on in a build that selects the newest commit (null when it is unknown).
 * `options.memoryAfter` names transitions after which retained memory is read, which
 * changes what the journey measures after them (`--memory-after`).
 */
function context(d, base, journey, rows, options) {
  const facts = options.facts ?? {};
  const newestCommit = options.newestCommit ?? null;
  const memoryAfter = new Set(options.memoryAfter ?? []);
  const measure = async (spec) => {
    const load1 = options.loadavg ? options.loadavg() : null;
    const row = await d.measure({ journey, ...spec, memory: memoryAfter.has(spec.id) });
    row.load1 = load1;
    const landed = spec.subjectByLanding?.[row.landing];
    if (landed) {
      row.subject = landed;
    }
    rows.push(row);
    if (options.log) {
      options.log(row);
    }
    if (!row.ok && !options.keepGoing) {
      throw new Refusal("stopped", `${row.id} refused; the pass stops at its first refusal`);
    }
    await d.park();
    // Time spent waiting for milestones comes out of the gap, so the next transition
    // starts when it did before milestones existed (unless the wait was longer).
    await sleep(Math.max(0, (spec.gapMs ?? 700) - (row.extraWaitMs ?? 0)));
    return row;
  };
  const setupClick = async (selector, readySource, what, timeoutMs = 30000) => {
    await d.click(selector);
    const ok = await d.waitFor(`(${readySource})()`, timeoutMs);
    if (!ok) {
      throw new Refusal("setup", `${what} did not become ready`);
    }
    await d.park();
    await sleep(900);
  };
  const land = async (p, settleMs = 2500) => {
    await d.navigate(`${base}/view/${p}`);
    const ok = await d.waitFor(`!!window.__tr && (${fileReady(p.replace(/\/$/, ""))})()`, 60000);
    if (!ok) {
      throw new Refusal("setup", `landing on ${p} did not become ready`);
    }
    if (options.recordStartup) {
      facts.startup = await d.evaluate(`({
        timeOrigin: performance.timeOrigin,
        landingReadyObservedMs: performance.now()
      })`);
    }
    await d.park();
    await sleep(settleMs);
    if (options.recordStartup) {
      Object.assign(
        facts.startup,
        await d.evaluate(`({
        browsingSetupStartsMs: performance.now(),
        warmupInFlight: window.metabrowser?.perf?.snapshot()?.fetches_in_flight ?? null,
      })`),
      );
    }
  };
  // A subject row, mounted. A virtualized list mounts only the rows near its viewport, so
  // when `scroller` is given and the row is absent, the list is scrolled from the top one
  // screen at a time, before any clock starts, until the row mounts or the list ends.
  // Where the row sat (its offset in the list's content, and the screens scrolled) is
  // recorded under the journey's facts, so a list that moved shows in the record.
  const requireRow = async (selector, what, scroller = null) => {
    const sel = J(selector);
    let found = await d.waitFor(`!!document.querySelector(${sel})`, scroller ? 5000 : 20000);
    let screens = 0;
    if (!found && scroller) {
      const sc = J(scroller);
      await d.evaluate(
        `(() => { const s = document.querySelector(${sc}); if (s) { s.scrollTop = 0; } })()`,
      );
      for (let i = 0; i < 60 && !found; i++) {
        found = await d.waitFor(`!!document.querySelector(${sel})`, 1500);
        if (found) {
          break;
        }
        const moved = await d.evaluate(
          `(() => { const s = document.querySelector(${sc}); if (!s) { return false; } const before = s.scrollTop; s.scrollTop = before + Math.max(200, s.clientHeight * 0.8); return s.scrollTop > before; })()`,
        );
        screens += 1;
        if (!moved) {
          found = await d.waitFor(`!!document.querySelector(${sel})`, 1500);
          break;
        }
      }
    }
    if (!found) {
      throw new Refusal("subject_missing", `${what} is not listed`);
    }
    if (scroller) {
      facts[what] = {
        ...(await d.evaluate(`(() => {
          const s = document.querySelector(${J(scroller)});
          const r = document.querySelector(${sel});
          if (!s || !r) { return {}; }
          return { offsetPx: Math.round(r.getBoundingClientRect().top - s.getBoundingClientRect().top + s.scrollTop) };
        })()`)),
        screens,
      };
    }
  };
  return {
    d,
    base,
    measure,
    setupClick,
    land,
    requireRow,
    facts,
    newestCommit,
    firstVisit: options.recordStartup === true,
    pullSubjects: options.pullSubjects,
    changesHunks: options.changesHunks,
  };
}

// The scroll container of every navigation panel.
const NAV_SCROLLER = "#tree-content";

const click = (selector) => ({ kind: "click", selector });
const hoverClick = (selector, hoverMs = 400) => ({ kind: "hover-click", selector, hoverMs });

async function expandFolders(ctx, folders) {
  for (const f of folders) {
    await ctx.requireRow(folderRow(f), `folder ${f}`);
    const expanded = await ctx.d.evaluate(
      `document.querySelector(${J(folderRow(f))}).getAttribute("aria-expanded") === "true"`,
    );
    if (!expanded) {
      await ctx.setupClick(folderRow(f), folderExpandedReady(f, true), `expanding ${f}`);
    }
  }
}

// ---------------------------------------------------------------------------
// Journeys. Each opens its own fresh browser profile; see transitions.mjs.

async function landing(ctx) {
  const p = SUBJECTS.landing;
  const row = await ctx.measure({
    id: "landing.cold_markdown",
    subject: p,
    input: { kind: "navigate", url: `${ctx.base}/view/${p}` },
    ready: fileReady(p),
    converged: fileConverged(p),
    subjectRequest: fileRequest(p),
    milestones: landingMilestones(p),
    settleMs: 1500,
    timeoutMs: 60000,
  });
  await sleep(Math.max(0, 2000 - Math.max(0, (row.extraWaitMs ?? 0) - 700)));
  await ctx.measure({
    id: "landing.reload",
    subject: p,
    input: { kind: "reload" },
    ready: fileReady(p),
    converged: fileConverged(p),
    subjectRequest: fileRequest(p),
    milestones: landingMilestones(p),
    settleMs: 1500,
    timeoutMs: 60000,
  });
}

async function files(ctx) {
  const F = SUBJECTS.files;
  await ctx.land(F.markdown_small);
  await expandFolders(ctx, SUBJECTS.filesExpand);
  await ctx.setupClick(fileRow(F.markdown_small), fileReady(F.markdown_small), "README.md");
  await sleep(1500);
  // The large source file declares its time to highlighted (revision 6).
  const highlighted = (k) =>
    k === "source_large" ? { milestones: { sourceHighlighted: sourceHighlighted(F[k]) } } : {};
  const visit = (id, p, input = click(fileRow(p)), extra = {}) =>
    ctx.measure({
      id,
      subject: p,
      input,
      ready: fileReady(p),
      converged: fileConverged(p),
      subjectRequest: fileRequest(p),
      ...extra,
    });
  for (const k of [
    "markdown_large",
    "markdown_mid",
    "source_large",
    "source_small",
    "json",
    "diff",
    "image",
    "binary",
  ]) {
    await visit(`files.cold.${k}`, F[k], undefined, highlighted(k));
  }
  for (const k of ["source_large", "json", "markdown_small", "markdown_large"]) {
    await visit(`files.revisit.${k}`, F[k], undefined, highlighted(k));
  }
  await visit("files.history_back", F.markdown_small, { kind: "history", delta: -1 });
  await visit("files.history_forward", F.markdown_large, { kind: "history", delta: 1 });
  await visit(
    "files.hover_click.markdown",
    F.markdown_hover,
    hoverClick(fileRow(F.markdown_hover)),
  );
}

/** The path of the visible tree row `delta` rows from the selected one. */
const treeNeighbor = (ctx, delta) =>
  ctx.d.evaluate(`(() => {
    const rows = Array.from(document.querySelectorAll("#tab-files .tree-item")).filter((r) => r.offsetParent !== null);
    const i = rows.findIndex((r) => r.classList.contains("selected"));
    const n = rows[i + ${delta}];
    return n ? n.dataset.path : null;
  })()`);

async function keyboard(ctx) {
  const start = SUBJECTS.keyboardStart;
  await ctx.land(start);
  // A real click on the selected row gives the tree keyboard focus.
  await ctx.setupClick(fileRow(start), fileReady(start), start);
  const neighbor = (delta) => treeNeighbor(ctx, delta);
  const step = async (id, keyName, delta, expected) => {
    const p = await neighbor(delta);
    if (p !== expected) {
      throw new Refusal("subject_missing", `${keyName} would open ${p}, expected ${expected}`);
    }
    await ctx.measure({
      id,
      subject: p,
      input: { kind: "key", key: keyName },
      ready: fileReady(p),
      converged: fileConverged(p),
      subjectRequest: fileRequest(p),
    });
  };
  let i = 0;
  for (const p of SUBJECTS.keyboardDown) {
    i += 1;
    await step(`keyboard.down_cold.${i}`, "ArrowDown", 1, p);
  }
  i = 0;
  for (const p of SUBJECTS.keyboardUp) {
    i += 1;
    await step(`keyboard.up_revisit.${i}`, "ArrowUp", -1, p);
  }
}

async function views(ctx) {
  const tabs = () =>
    ctx.d.evaluate(
      `Array.from(document.querySelectorAll(${J(`${ACTIVE_HOST} > .tab-bar > .tab-btn, #preview-pane > .tab-bar > .tab-btn`)})).map((b) => b.dataset.tab)`,
    );
  const cycle = async (label, p, folder = false) => {
    const names = await tabs();
    if (names.length < 2) {
      throw new Refusal("subject_missing", `${p} offers views ${names.join(",")}`);
    }
    const [a, b] = names;
    const go = (id, v, settleMs) =>
      ctx.measure({
        id,
        subject: `${p} ${v}`,
        input: click(viewTab(v)),
        ready: viewReady(v, p, folder),
        converged: viewConverged(v, p, folder),
        settleMs,
      });
    await go(`views.${label}.first`, b, 700);
    await go(`views.${label}.revisit`, a);
    await go(`views.${label}.revisit_2`, b);
  };
  await ctx.land(SUBJECTS.viewsMarkdown);
  await cycle("markdown", SUBJECTS.viewsMarkdown);
  await ctx.setupClick(fileRow(SUBJECTS.viewsJson), fileReady(SUBJECTS.viewsJson), "JSON file");
  await sleep(1000);
  await cycle("json", SUBJECTS.viewsJson);
  const folder = SUBJECTS.viewsFolder;
  await ctx.setupClick(folderRow(folder), folderExpandedReady(folder, true), `${folder}/`);
  await sleep(1500);
  await cycle("folder", folder, true);
}

// The Commits landing. Main's 19a36c5b (2026-11-13) made every switch to Commits select
// the newest commit and show it. Before it, a switch showed the tab's prompt ("Select a
// commit to preview") on a first visit and the last commit read after that. Revision 5
// accepts either landing as the subject of a switch, and records which one it saw
// (`landing`): `empty` for the prompt, `newest` for the newest commit, `restored` for the
// commit read before. The newest commit is named by identity: the head of the server's
// git log (`facts.git_log_head`), the first commit of the first page the panel selects.
// Without it, only the prompt is accepted. A subject that is itself the newest commit
// reads `newest` under either build.
//
// The landing that made a switch ready must be the one it converged on: a build that
// paints the prompt and then the newest commit would otherwise be timed at the prompt
// (review A of #417). The ready predicate keeps the branch that first held on the
// recorder (`readyBranch`, cleared when a transition is armed), and `converged` refuses
// a switch whose settled landing is another.
const commitsList = listReady("git", ".git-graph-row", ":scope > .preview-empty");
const commitsListConverged = listConverged(
  "git",
  ".git-graph-row",
  ":scope > .preview-empty",
  ".git-commit-view",
);
// The prompt on an address that names no commit. The newest landing's own failure, "Could
// not load this commit.", is a `.preview-empty` on `/commit/<newest>`, and is not it.
const emptyLanding = `() => !location.pathname.startsWith("/commit/") && (${commitsList})()`;
// The list is shown and the newest commit is shown beside it, on its own address, as a
// commit a click opened would be.
const newestLanding = (newest) =>
  `() => (${listShown("git", ".git-graph-row")})() && (${commitReady(newest)})()`;
// Ready on the first branch, [name, ready, converged], to hold; the branch is kept.
const eitherReady = (branches) => `() => {
  const R = window.__tr;
  ${branches.map(([name, ready]) => `if ((${ready})()) { if (R && R.readyBranch == null) { R.readyBranch = ${J(name)}; } return true; }`).join("\n  ")}
  return false;
}`;
const eitherConverged = (branches, neither) => `() => {
  const at = window.__tr ? window.__tr.readyBranch : null;
  ${branches.map(([name, ready, converged]) => `if ((${ready})()) { const moved = at && at !== ${J(name)} ? "ready on " + at + ", converged on " + ${J(name)} : ""; return [moved, (${converged})()].filter(Boolean).join("; "); }`).join("\n  ")}
  return ${J(neither)};
}`;
const listBranches = (newest) => [
  ["empty", emptyLanding, commitsListConverged],
  ...(newest ? [["newest", newestLanding(newest), commitConverged(newest)]] : []),
];
const commitsLanding = (newest) => eitherReady(listBranches(newest));
const commitsLandingConverged = (newest) =>
  eitherConverged(
    listBranches(newest),
    "neither the Commits prompt nor the newest commit is shown",
  );
// A switch back to Commits after a commit was read: that commit, or the newest.
const subjectBranches = (rev, newest) => [
  ["restored", commitReady(rev), commitConverged(rev)],
  ...(newest ? [["newest", newestLanding(newest), commitConverged(newest)]] : []),
];
const commitSubjectLanding = (rev, newest) => eitherReady(subjectBranches(rev, newest));
const commitSubjectLandingConverged = (rev, newest) =>
  eitherConverged(
    subjectBranches(rev, newest),
    "neither the commit read before nor the newest commit is shown",
  );
const landingKind = (newest, restored = null) => `() => {
  const pane = document.getElementById("preview-pane");
  const root = ${activeRoot("pane")};
  const prompt = root && root.querySelector(":scope > .preview-empty");
  if (prompt) {
    return location.pathname.startsWith("/commit/") ? "other " + location.pathname + ": " + prompt.textContent.trim().slice(0, 60) : "empty";
  }
  const v = root && root.querySelector(":scope > .git-commit-stage > .git-commit-view");
  const rev = v ? v.dataset.revision : null;
  if (rev && rev === ${J(newest)}) { return "newest"; }
  if (rev && rev === ${J(restored)}) { return "restored"; }
  return "other " + rev;
}`;
const newestRequests = (newest) => (newest ? commitRequest(newest) : []);

/** The Commits landing predicates, for the instrument's own tests. */
export const COMMITS_LANDING = {
  prompt: commitsList,
  ready: commitsLanding,
  converged: commitsLandingConverged,
  subjectReady: commitSubjectLanding,
  subjectConverged: commitSubjectLandingConverged,
  kind: landingKind,
};
const pullsListReady = (firstVisit) =>
  listReady(
    "pulls",
    "a.github-pulls-row",
    ":scope > .pull-request-list-host",
    optionalChangeTally(firstVisit),
  );
const pullsListConverged = (firstVisit) =>
  listConverged(
    "pulls",
    "a.github-pulls-row",
    ":scope > .pull-request-list-host",
    ".pull-request-host",
    optionalChangeTally(firstVisit),
  );

// A visible pull row can be used while its optional changed-lines tally finishes.
function optionalChangeTally(firstVisit) {
  return firstVisit ? '.github-pulls-change-pending[aria-hidden="true"]' : null;
}

export const PULLS_LIST = { ready: pullsListReady, converged: pullsListConverged };

// The filter chips are named by their own container, not by the panel that holds it, so a
// build that moves them into the navigation's toolbar slot is measured the same way.
async function closedPulls(ctx, numbers) {
  await ctx.setupClick(
    '.github-pulls-filters .chip[data-chip-value="closed"]',
    `() => document.querySelectorAll("#tab-pulls a.github-pulls-row").length > 4 && document.querySelector('#tab-pulls ul.github-pulls-list[data-filter="closed"]') !== null`,
    "Closed pull requests",
  );
  for (const n of numbers) {
    await ctx.requireRow(pullRow(n), `pull request #${n}`, NAV_SCROLLER);
  }
  await sleep(1500);
}

async function mainTabs(ctx) {
  const file = SUBJECTS.mainTabsFile;
  const rev = SUBJECTS.mainTabsCommit;
  const pr = ctx.pullSubjects?.[0] ?? SUBJECTS.mainTabsPull;
  const newest = ctx.newestCommit;
  await ctx.land(file);
  await ctx.requireRow(navTab("pulls"), "the Pulls tab");
  const toFiles = (id) =>
    ctx.measure({
      id,
      subject: file,
      input: click(navTab("files")),
      ready: fileReady(file),
      converged: fileConverged(file),
      subjectRequest: fileRequest(file),
    });
  const toCommits = (id, settleMs) =>
    ctx.measure({
      id,
      subject: "Commits list",
      input: click(navTab("git")),
      ready: commitsLanding(newest),
      converged: commitsLandingConverged(newest),
      landing: landingKind(newest),
      subjectRequest: newestRequests(newest),
      emptyState: true,
      settleMs,
      timeoutMs: 30000,
    });
  const toPulls = (id, settleMs) =>
    ctx.measure({
      id,
      subject: "Pulls list",
      input: click(navTab("pulls")),
      ready: pullsListReady(ctx.firstVisit),
      converged: pullsListConverged(ctx.firstVisit),
      emptyState: true,
      settleMs,
      timeoutMs: 30000,
    });
  await toCommits("main.files_to_commits.first", 900);
  await toFiles("main.commits_to_files.first");
  await toCommits("main.files_to_commits.again");
  await toFiles("main.commits_to_files.again");
  await toPulls("main.files_to_pulls.first", 1500);
  await toFiles("main.pulls_to_files.first");
  await toPulls("main.files_to_pulls.again");
  await toCommits("main.pulls_to_commits");
  await toPulls("main.commits_to_pulls");
  await toFiles("main.pulls_to_files.again");

  // Give Commits and Pulls a selected subject, then repeat the round trip.
  await ctx.setupClick(navTab("git"), commitsLanding(newest), "Commits");
  await ctx.requireRow(commitRow(rev), `commit ${rev.slice(0, 8)}`, NAV_SCROLLER);
  await ctx.setupClick(commitRow(rev), commitReady(rev), `commit ${rev.slice(0, 8)}`);
  await ctx.setupClick(navTab("pulls"), pullsListReady(ctx.firstVisit), "Pulls");
  await closedPulls(ctx, [pr]);
  await ctx.setupClick(pullRow(pr), pullReady(pr), `pull request #${pr}`, 60000);
  await sleep(1500);
  await ctx.setupClick(navTab("files"), fileReady(file), file);
  // A build that selects the newest commit on every switch lands there, not on `rev`.
  const subjectCommit = (id) =>
    ctx.measure({
      id,
      subject: rev,
      input: click(navTab("git")),
      ready: commitSubjectLanding(rev, newest),
      converged: commitSubjectLandingConverged(rev, newest),
      landing: landingKind(newest, rev),
      // The subject a row names is the commit it landed on.
      subjectByLanding: newest ? { newest } : null,
      subjectRequest: [...commitRequest(rev), ...newestRequests(newest)],
      settleMs: 800,
      timeoutMs: 30000,
    });
  const subjectPull = (id) =>
    ctx.measure({
      id,
      subject: `#${pr}`,
      input: click(navTab("pulls")),
      ready: pullReady(pr),
      converged: pullConverged(pr),
      subjectRequest: pullRequest(pr),
      subjectPull: pr,
      milestones: pullMilestones(pr, ""),
      settleMs: 1200,
      timeoutMs: 30000,
    });
  await subjectCommit("main_subject.files_to_commits");
  await subjectPull("main_subject.commits_to_pulls");
  await toFiles("main_subject.pulls_to_files");
  await subjectPull("main_subject.files_to_pulls");
  await subjectCommit("main_subject.pulls_to_commits");
  await toFiles("main_subject.commits_to_files");
}

async function commits(ctx) {
  const C = SUBJECTS.commits;
  const newest = ctx.newestCommit;
  await ctx.land(SUBJECTS.landing);
  await ctx.requireRow(navTab("git"), "the Commits tab");
  await ctx.measure({
    id: "commits.first_show",
    subject: "Commits list",
    input: click(navTab("git")),
    ready: commitsLanding(newest),
    converged: commitsLandingConverged(newest),
    landing: landingKind(newest),
    subjectRequest: newestRequests(newest),
    emptyState: true,
    settleMs: 900,
    timeoutMs: 30000,
  });
  await sleep(1500);
  for (const rev of [...C.cold, C.hover]) {
    await ctx.requireRow(commitRow(rev), `commit ${rev.slice(0, 8)}`, NAV_SCROLLER);
  }
  const visit = (id, rev, input = click(commitRow(rev))) =>
    ctx.measure({
      id,
      subject: rev,
      input,
      ready: commitReady(rev),
      converged: commitConverged(rev),
      subjectRequest: commitRequest(rev),
      settleMs: 800,
      timeoutMs: 30000,
    });
  let i = 0;
  for (const rev of C.cold) {
    i += 1;
    await visit(`commits.cold.${i}`, rev);
  }
  await visit("commits.revisit.1", C.cold[0]);
  await visit("commits.revisit.2", C.cold[1]);
  await visit("commits.hover_click", C.hover, hoverClick(commitRow(C.hover)));
}

async function pulls(ctx) {
  const [first, second, third, fourth] = ctx.pullSubjects ?? Object.values(SUBJECTS.pulls);
  const P = { first, second, third, fourth };
  await ctx.land(SUBJECTS.landing);
  await ctx.requireRow(navTab("pulls"), "the Pulls tab");
  await ctx.measure({
    id: "pulls.first_show",
    subject: "Pulls list",
    input: click(navTab("pulls")),
    ready: pullsListReady(ctx.firstVisit),
    converged: pullsListConverged(ctx.firstVisit),
    emptyState: true,
    settleMs: 1500,
    timeoutMs: 30000,
  });
  await sleep(1500);
  await closedPulls(ctx, [P.first, P.second, P.third, P.fourth]);
  const open = (id, n, input, tab = "", settleMs = 1500) =>
    ctx.measure({
      id,
      subject: `#${n}${tab ? `/${tab}` : ""}`,
      input,
      ready: pullReady(n, tab),
      converged: pullConverged(n, tab),
      subjectRequest: pullRequest(n),
      subjectPull: n,
      milestones: pullMilestones(n, tab, ctx.changesHunks),
      settleMs,
      timeoutMs: 60000,
      gapMs: 1500,
    });
  await open("pulls.list_to_pr.cold", P.first, click(pullRow(P.first)), "", 2500);
  await open("pulls.tab.changes_first", P.first, click(pullTab(P.first, "files")), "files", 2500);
  await open("pulls.tab.checks_first", P.first, click(pullTab(P.first, "checks")), "checks");
  await open("pulls.tab.conversation_revisit", P.first, click(pullTab(P.first, "")));
  await open("pulls.tab.changes_revisit", P.first, click(pullTab(P.first, "files")), "files");
  await open("pulls.tab.conversation_revisit_2", P.first, click(pullTab(P.first, "")));
  await open("pulls.pr_to_pr.cold", P.second, click(pullRow(P.second)), "", 2500);
  await open("pulls.pr_to_pr.revisit", P.first, click(pullRow(P.first)));
  await open("pulls.pr_to_pr.hover_click", P.third, hoverClick(pullRow(P.third)), "", 2500);
  await open("pulls.tab.changes_first_2", P.third, click(pullTab(P.third, "files")), "files", 2500);
  await open("pulls.history_back", P.third, { kind: "history", delta: -1 });
  await open("pulls.tab.changes_revisit_2", P.third, click(pullTab(P.third, "files")), "files");
  // A row link opens the other pull request on its Conversation tab.
  await open("pulls.pr_changes_to_pr", P.fourth, click(pullRow(P.fourth)), "", 2500);
}

async function tree(ctx) {
  await ctx.land(SUBJECTS.landing);
  const [docs, src, nested] = SUBJECTS.tree;
  const toggle = (id, p, expanded) =>
    ctx.measure({
      id,
      subject: `${p}/`,
      input: click(folderRow(p)),
      ready: folderExpandedReady(p, expanded),
      converged: folderConverged(p, expanded),
      subjectRequest: fileRequest(p),
      settleMs: 900,
      gapMs: 1200,
    });
  await toggle("tree.expand.docs", docs, true);
  await toggle("tree.expand.src", src, true);
  await toggle("tree.collapse.src", src, false);
  await toggle("tree.reexpand.src", src, true);
  await toggle("tree.expand_nested.src_metabrowser", nested, true);
}

const paletteOpen = `() => {
  const overlay = document.querySelector(".search-palette-overlay");
  const input = document.querySelector(".search-palette-input");
  return !!overlay && !overlay.hidden && !!input && document.activeElement === input && input.getBoundingClientRect().height > 0;
}`;
const PALETTE_ROWS = '.search-palette-results [role="option"]';
// Both kinds of result are listed for the exact query.
const paletteResults = (q) => `() => {
  if (!(${paletteOpen})()) { return false; }
  if (document.querySelector(".search-palette-input").value !== ${J(q)}) { return false; }
  const rows = Array.from(document.querySelectorAll(${J(PALETTE_ROWS)}));
  return rows.some((r) => r.classList.contains("search-palette-option-pull")) && rows.some((r) => !r.classList.contains("search-palette-option-pull"));
}`;
const paletteConverged = (q) => `() => {
  const issues = [];
  if (!(${paletteResults(q)})()) { issues.push("results for both kinds not shown"); }
  const selected = document.querySelectorAll('.search-palette-results [role="option"][aria-selected="true"]').length;
  if (selected !== 1) { issues.push("selected options " + selected); }
  const status = (document.querySelector(".search-palette-status") || {}).textContent || "";
  if (/search/i.test(status)) { issues.push("status " + status.slice(0, 60)); }
  return issues.join("; ");
}`;

async function palette(ctx) {
  await ctx.land(SUBJECTS.landing);
  if (!(await ctx.d.waitFor(`(${shellToolsReady})()`, 30000))) {
    throw new Refusal("setup", "shell tools did not load");
  }
  await sleep(1000);
  await ctx.measure({
    id: "palette.open",
    subject: "Quick Search",
    input: { kind: "key", key: "t" },
    ready: paletteOpen,
    converged: `() => (${paletteOpen})() ? "" : "palette not open with its input focused"`,
    settleMs: 600,
  });
  const q = SUBJECTS.paletteQuery;
  await ctx.measure({
    id: "palette.query",
    subject: J(q),
    input: { kind: "type", text: q },
    ready: paletteResults(q),
    converged: paletteConverged(q),
    list: { rows: PALETTE_ROWS },
    settleMs: 1500,
  });
}

async function skim(ctx) {
  const start = SUBJECTS.skimStart;
  const target = SUBJECTS.skimTarget;
  await ctx.land(start);
  await ctx.setupClick(fileRow(start), fileReady(start), start);
  const p = await treeNeighbor(ctx, 6);
  if (p !== target) {
    throw new Refusal("subject_missing", `six rows below ${start} is ${p}, expected ${target}`);
  }
  await ctx.measure({
    id: "skim.held_arrow_down",
    subject: target,
    input: { kind: "key-repeat", key: "ArrowDown", count: 6, intervalMs: 60 },
    ready: fileReady(target),
    converged: fileConverged(target),
    subjectRequest: fileRequest(target),
    settleMs: 1500,
  });
}

// Hover dwell swept over registered lengths (H94, revision 6): for each length in
// SUBJECTS.dwell.ms, the pointer rests on a cold file's row that long, then presses. The
// clock starts at the press, so the dwell is the time a build has to prepare the subject
// before it; a build that shows the subject during the hover refuses
// (`ready_before_input`).
async function dwell(ctx) {
  const D = SUBJECTS.dwell;
  await ctx.land(SUBJECTS.landing);
  await expandFolders(ctx, ["docs"]);
  for (const p of D.files) {
    await ctx.requireRow(fileRow(p), p);
  }
  await sleep(1000);
  for (const [i, ms] of D.ms.entries()) {
    const p = D.files[i];
    await ctx.measure({
      id: `dwell.hover_click.${ms}`,
      subject: p,
      input: hoverClick(fileRow(p), ms),
      ready: fileReady(p),
      converged: fileConverged(p),
      subjectRequest: fileRequest(p),
    });
  }
}

async function reveal(ctx) {
  const p = SUBJECTS.revealFile;
  await ctx.measure({
    id: "reveal.deep_landing",
    subject: p,
    input: { kind: "navigate", url: `${ctx.base}/view/${p}` },
    ready: fileReady(p),
    converged: fileConverged(p),
    subjectRequest: fileRequest(p),
    settleMs: 1500,
    timeoutMs: 60000,
  });
}

export const JOURNEYS = {
  landing,
  files,
  keyboard,
  views,
  maintabs: mainTabs,
  commits,
  pulls,
  tree,
  palette,
  skim,
  reveal,
  dwell,
};

/** In-page milestone predicates, for the instrument's own tests. */
export const MILESTONES = { sourceHighlighted, prChangesHunk };

/** Run one journey on an open browser; transition rows are appended to `rows`. */
export async function runJourney(name, d, base, rows, options = {}) {
  const fn = JOURNEYS[name];
  if (!fn) {
    throw new Error(`unknown journey ${name}`);
  }
  await fn(context(d, base, name, rows, options));
}
