// The pull request header's box, laid out by a real engine: the production page module
// and its stylesheets, mounted on recorded records in headless Chrome.
//
//   CHROME_BIN=/path/to/chrome KPRESS_STATIC=/dir/with/css/and/fonts \
//     CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/github-pull-header-chrome.mjs [--part NAME]
//
// CHROME_PROFILES is where Chrome's profile goes (tests/dom/chrome-session.mjs);
// tests/test_github_pull_header_chrome.py owns it and removes it.
//
// The session runs in parts, each its own browser and its own pytest case with its own
// bound, since all of it ran past one test's 45 s on a CI runner. `launch` starts Chrome,
// loads the page, and loads every face it declares, and nothing else, so the first Chrome
// start of a CI job, the slowest there, has a case of its own. Then the header at its widest
// two widths, its middle two, and its narrowest two (`header-wide`, `header-middle`,
// `header-narrow`), the offers the status row draws (`offers`), the Pulls rows (`pulls`),
// the run badge (`badges`), the label chips' colors in both themes (`labels`), the Diff
// summary's row while its comparison is read, as it arrives, as it fails, and as the same
// pull request is opened again in the document (`summary-wait`), a page mounted with no
// record in hand as its record lands (`cold-landing`), and the View on GitHub button after
// the title's number (`counterpart`). With no part it runs every one. Each part writes how long
// each of its steps took to stderr.
//
// KPRESS_STATIC holds KPress's style-tokens.css and the faces it names, which
// tests/test_github_pull_header_chrome.py copies out of the installed package, so the
// header is set in the faces the shell uses.
//
// The header is reserved at first paint, so a record that has not arrived and every
// loaded record with labels and nothing to say on its status line lay out to one height on
// every tab, row by row, and the tab bar under it starts at one place; a record with no
// labels has no labels row, and lays out to that height less the row and its gap (mb-2u08).
// The status line is there only while it has something to say, here an offer, and is then
// a metadata line, as tall as the author's row above it, one line and one gap more; a rate
// limit's hold is said in the freshness note's place and adds none (mb-ne91). The note is
// whole beside the author's sentence or out of view, and the sentence whole while it shows;
// a hold is never out of view, cut short instead. That is layout, which no browserless DOM
// can compute: the stylesheet text passed with a state badge whose first flex item was a
// zero-height sizer, which hung the badge below the line and made the loaded header 5.6 px
// taller than the empty one. And no record's row may end past the header: an offer kept
// whole ran 262 px past it in a 360 px pane, and the pane scrolled sideways. The row
// structure itself is pinned browserless in github-pull-page-mount-behavior.js.
//
// The session also lays out Pulls rows as their stack places arrive, and the file
// header as a run's status badge changes its label in place (RUN_BADGE below).
import fs from "node:fs";
import http from "node:http";
import { createRequire } from "node:module";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";
import { textBaseline } from "./text-baseline.mjs";

// The SDK's age builder over the ages a fake plays (sdk-ref-fixture.js), its source
// interpolated into a page script, so a page draws the labels the session chose.
const { agesFrom } = createRequire(import.meta.url)("./sdk-ref-fixture.js");

const root = path.resolve(import.meta.dirname, "../..");
const STATIC = path.join(root, "src/metabrowser/static");
const GITHUB = path.join(root, "src/metabrowser/builtin_plugins/github");
const DIFF = path.join(root, "src/metabrowser/builtin_plugins/diff");
const fixtures = createRequire(import.meta.url);
const fixtureResponses = JSON.stringify({
  ...fixtures("../fixtures/github-pull-page-responses.json"),
  ...fixtures("../fixtures/github-pull-page-followed-head.json"),
});
const LABEL_COLORS = path.join(root, "tests/fixtures/github-label-colors.json");
const KPRESS = process.env.KPRESS_STATIC ? path.resolve(process.env.KPRESS_STATIC) : null;
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
// A record's title is as tall as its own lines (whole multiples of one title line), and the
// cold header's holds two (mb-wcbc, mb-892r, github/styles.css): how much taller or shorter a
// header is than the cold one for its title, verifying every row below keeps exact height.
const titleGivesBack = (shape, cold) => {
  const title = (measured) =>
    measured.rows.find((row) => row.row === "title")?.height ?? Number.NaN;
  const line = title(cold) / 2;
  const height = title(shape);
  const delta = Math.round((height - title(cold)) * 100) / 100;
  const lines = line > 0 ? Math.round(height / line) : Number.NaN;
  return { delta, title: height, ok: lines >= 1 && Math.abs(height - lines * line) <= 0.5 };
};

// The scripts the SDK's ref helpers need, in the order tests/dom/sdk-sandbox.js loads them.
const SDK = [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "plugin-sdk.js",
  // `metabrowser.menus`, the closing every menu has, which the stack menu and the
  // views' menus use, and the shell tool it forwards to.
  "filter-controls.js",
  "menus.js",
  "plugin-sdk-views.js",
];
const PAGE = `<!doctype html><html><head><meta charset="utf-8"><title>pull header</title>
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/github/styles.css">
<link rel="stylesheet" href="/diff/styles.css">
<script>
  window.METABROWSER_SETTINGS = { SYNTAX_HIGHLIGHT_MAX_BYTES: 524288, SYNTAX_LANGUAGE_BY_BASENAME: {}, SYNTAX_LANGUAGE_BY_EXTENSION: {} };
  window.MetabrowserIcons = { copy: '<svg data-icon="copy"></svg>' };
</script>
<script src="/static/changed-files-tree.js"></script>
${SDK.map((name) => `<script src="/static/${name}"></script>`).join("\n")}
</head><body><div id="preview-pane" class="preview-pane"></div></body></html>`;

const TYPES = {
  ".css": "text/css",
  ".js": "text/javascript",
  ".json": "application/json",
  ".woff2": "font/woff2",
};
function serve() {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    let file = null;
    if (url.pathname === "/" || url.pathname.startsWith("/pull/")) {
      response.writeHead(200, { "content-type": "text/html" });
      response.end(PAGE);
      return;
    }
    if (url.pathname === "/fixtures.json") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(fixtureResponses);
      return;
    }
    if (url.pathname.startsWith("/static/")) {
      file = path.join(STATIC, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/github/")) {
      file = path.join(GITHUB, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/diff/")) {
      file = path.join(DIFF, url.pathname.slice(6));
    } else if (KPRESS && url.pathname.startsWith("/kpress/")) {
      file = path.join(KPRESS, url.pathname.slice(8));
    }
    const within = [root, KPRESS].filter(Boolean).some((dir) => file?.startsWith(dir));
    if (!file || !within || !fs.existsSync(file)) {
      response.writeHead(404);
      response.end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "text/plain" });
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

// In the page: a change set five folders deep, and a function that opens the Diff summary
// drawn in a place and reads where its header and every row of its tree start, once its
// travel is over (docs/design-system.md, "Diff Summary": the tree's first level starts one
// --tree-indent in from the header, and each level one more).
const NESTED_SUMMARY = `(() => {
  const paths = ["top.py", "a/f.py", "a/b/f.py", "a/b/c/f.py", "a/b/c/d/f.py", "a/b/c/d/g.py"];
  const files = paths.map((path) => ({ kind: "modified", old: { path }, new: { path }, additions: 1, deletions: 0 }));
  return { manifest: { totals: { files: paths.length, additions: paths.length, deletions: 0, exact: true }, files } };
})()`;
const SUMMARY_INDENT = `async (place) => {
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const toggle = place.querySelector(".diff-summary-toggle");
  toggle.click();
  const deadline = performance.now() + 10000;
  const open = () => {
    const body = place.querySelector(".diff-summary-body");
    return body && !body.classList.contains("diff-summary-body-collapsed") && body.querySelector('[role="treeitem"]');
  };
  while (!open() && performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  // The box travels open in --transition-fast: wait for that travel itself, and for one that
  // replaced it, as a travel retargeted when the box's height changes is.
  const travels = () => place.querySelector(".diff-summary-body")?.getAnimations() ?? [];
  while (travels().length > 0 && performance.now() < deadline) {
    await Promise.allSettled(travels().map((travel) => travel.finished));
  }
  await frames();
  const left = (node) => Math.round(node.getBoundingClientRect().left * 100) / 100;
  return {
    step: parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--tree-indent")),
    chevron: left(toggle.querySelector(".diff-summary-chevron")),
    words: left(toggle.querySelector(".change-line")),
    rows: [...place.querySelectorAll('.diff-summary-body [role="treeitem"]')].map((row) => ({
      id: row.dataset.id,
      level: Number(row.getAttribute("aria-level")),
      lead: left(row.children[0]),
      name: left(row.children[1]),
    })),
  };
}`;
/**
 * The rows of a measured tree that do not start one step per level in from its header: a
 * row's leading glyph, a folder's chevron or a file's letter, is a level's step past the
 * header's words, which start the header, its chevron after them (mb-hi4l, mb-f0pz).
 */
const offStep = (indent) =>
  indent === null
    ? ["not measured"]
    : indent.rows.filter(
        (row) =>
          Math.abs(row.lead - indent.words - indent.step * row.level) > 0.5 ||
          indent.chevron <= indent.words,
      );

// In the page: mount one record on one tab in a pane of one width and read the header's
// rows. The page's API is the one github-pull-page-mount-behavior.js mounts with, its ref
// helpers the production SDK's, and every request it makes answers 304.
const MEASURE = `async (name, change, tab, width) => {
  const recorded = window.__recorded ??= await (await fetch("/fixtures.json")).json();
  const page = window.__page ??= await import("/github/pull-page.js");
  const body = structuredClone(recorded[name].body);
  for (const envelope of [body, body.pull]) {
    // The recording keeps a record or a readiness another answer holds by that answer's name,
    // with any part it differs in beside the name, a dotted name for a part's part, as
    // github-pull-page-session.js reads it back.
    for (const field of ["record", "readiness"]) {
      const holder = envelope?.[field]?.same_as;
      if (holder !== undefined) {
        const { same_as: _held, ...own } = envelope[field];
        const value = structuredClone(recorded[holder].body[field]);
        for (const [part, kept] of Object.entries(own)) {
          const [outer, inner] = part.split(".");
          value[outer] = inner === undefined ? kept : { ...value[outer], [inner]: kept };
        }
        envelope[field] = value;
      }
    }
  }
  // A checkout, which has no pin, at the pull request's head draws the offer to browse it.
  if (change.checkoutAtHead) {
    body.pin = null;
    body.pin_ref = null;
  }
  // A title of two lines and more, cut short at two.
  if (change.longTitle) {
    body.record.pull.title = "Decide every region's box at first paint, so nothing that arrives later moves the tab bar, a stack, a label, or a Refresh";
  }
  if (change.lastRefresh) {
    body.state = "stale";
    body.last_refresh = change.lastRefresh;
  }
  // A hold that lifts in half an hour, today on most clocks, which the page says as a time of
  // day; the other lifts in 2099, which it says as a short date and time.
  if (change.liftSoon) {
    body.last_refresh = { ...change.lastRefresh, reset_at: new Date(Date.now() + 30 * 60_000).toISOString() };
  }
  // A pull request with no labels, which has no labels row (mb-2u08).
  if (change.noLabels) {
    body.record.pull.labels = [];
  }
  // Labels of each color the label part checks, in the theme it names.
  if (change.labels && body.record) {
    body.record.pull.labels = change.labels;
    body.repository_labels = change.repositoryLabels ?? [];
  }
  if (change.theme) {
    document.documentElement.dataset.theme = change.theme;
  }
  // A long login and long branch names, the head in a fork: the author gives way to the
  // merge, which stays whole.
  if (change.longNames) {
    const pull = body.record.pull;
    pull.author = "a-thirty-nine-character-github-login-x";
    pull.merged_by = "a-thirty-nine-character-github-login-y";
    pull.head = { ...pull.head, ref: "feature/a-rather-long-branch-name-for-the-header-row", repository: "someorganization/demo" };
    pull.base = { ...pull.base, ref: "release/2026-11-long-base-branch", repository: "octo/demo" };
  }
  window.fetch = async () => new Response(null, { status: 304 });
  history.replaceState(null, "", "/pull/" + body.number + (tab ? "/" + tab : ""));
  const pane = document.getElementById("preview-pane");
  pane.style.width = width + "px";
  const container = document.createElement("div");
  pane.replaceChildren(container);
  const mb = window.metabrowser;
  const handle = page.mountPullPage(
    container,
    { number: body.number, tab, reader: { initial: { etag: null, body }, fetchAfterMs: 60000 } },
    {
      createLoadingProgress: mb.createLoadingProgress,
      transitionLiveComparison: mb.transitionLiveComparison,
      errors: mb.errors,
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      ensureAsset: async () => {},
      whenIdle: mb.whenIdle,
      ensureKindAssets: async () => {},
      decorateExternalLink: mb.decorateExternalLink,
      // The link card's SDK methods, which the page calls as it draws, replaces, and puts
      // away its texts (static/plugin-sdk-views.js).
      previewLink: mb.previewLink,
      forgetPreview: mb.forgetPreview,
      disposePreviews: mb.disposePreviews,
      refChip: mb.refChip,
      refChipHtml: mb.refChipHtml,
      mergeRefs: mb.mergeRefs,
      mountRefMenus: mb.mountRefMenus,
      actorIdentity: mb.actorIdentity,
      titleNodes: mb.titleNodes,
      shortCommit: mb.shortCommit,
      countPartsNodes: mb.countPartsNodes,
      // Ages of the lengths a record's have, one per time in the order the page asks, so no
      // two read the same and the row of ages is as long as a real one: "now" for all of them
      // made a 275 px row, whole to 480 px, that never reached the links (B4 of review B on
      // #506).
      ...(${agesFrom})(
        document,
        (() => {
          const labels = ["12d ago", "5h ago", "3d ago"];
          const given = new Map();
          return (seconds) => {
            if (!given.has(seconds)) given.set(seconds, labels[given.size % labels.length]);
            return { label: given.get(seconds), className: "age" };
          };
        })(),
      ),
      formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
      formatInteger: (value) => Number(value).toLocaleString("en-US"),
      navigation: { href: () => "/view/" },
      sourceKind: () => "filesystem",
      repository: change.checkoutAtHead ? { revision: body.record?.pull?.head?.sha } : undefined,
      // A page with a repository's identity asks for the link resolver; the header reads no
      // text's links, so it answers as the SDK's loader does when the bundle cannot load.
      loadRepositoryLinks: async () => null,
      icons: { toggle: "" },
    },
  );
  await document.fonts.ready;
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await frames();
  // An avatar in the box the shell's identity draws, in the person glyph's place, without a
  // request: no fixture names an avatar the page may load, and most authors have one.
  if (change.avatar) {
    for (const box of container.querySelectorAll(".github-pull-meta .actor-avatar")) {
      const image = document.createElement("img");
      image.className = "actor-avatar-image";
      image.alt = "";
      image.width = 18;
      image.height = 18;
      box.replaceChildren(image);
    }
    await frames();
  }
  const header = container.querySelector(".github-pull-header");
  const box = (node) => node?.getBoundingClientRect();
  // How much of an element's width shows: what every box with an overflow between it and
  // the header leaves of it, so a part a clipping box cuts away counts as not shown.
  const shown = (node) => {
    const own = box(node);
    let left = own.left;
    let right = own.right;
    for (let up = node.parentElement; up && up !== header.parentElement; up = up.parentElement) {
      if (getComputedStyle(up).overflowX !== "visible") {
        left = Math.max(left, box(up).left);
        right = Math.min(right, box(up).right);
      }
    }
    return own.width > 0 ? Math.max(0, right - left) / own.width : 0;
  };
  const group = header.querySelector(".github-pull-branches .merge-refs");
  const mergeShown = group
    ? Math.min(
        ...[".merge-refs-source", ".merge-refs-arrow", ".merge-refs-target"].map((part) =>
          shown(group.querySelector(part)),
        ),
      )
    : null;
  const browseEl = header.querySelector(".github-pull-branches > :is(a, button)");
  const branchesRowEl = header.querySelector(".github-pull-branches");
  const browseLayout =
    browseEl && group && branchesRowEl
      ? (() => {
          const r2 = (value) => Math.round(value * 100) / 100;
          const bBox = box(browseEl);
          const tBox = box(group.querySelector(".merge-refs-target"));
          const gBox = box(group);
          const rowRight = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
          const sameLine = bBox.top < gBox.bottom - 0.5 && gBox.top < bBox.bottom - 0.5;
          const overlaps = sameLine && tBox.right > bBox.left + 0.5;
          return {
            text: browseEl.textContent.trim(),
            shown: Math.round(shown(browseEl) * 1000) / 1000,
            sameLine,
            overlaps,
            gap: sameLine ? r2(bBox.left - tBox.right) : r2(bBox.top - gBox.bottom),
            rightEdge: r2(bBox.right - rowRight),
          };
        })()
      : null;
  // Where the rows' parts and the labels are, and every row's height: the row of ages' badge,
  // ages, and Browse code, the author's sentence, and the branches.
  const places = () => ({
    parts: [".github-pull-badge", ".github-pull-ages", ".github-pull-ages-links", ".github-pull-action", ".github-pull-identity", ".merge-refs-source", ".merge-refs-arrow", ".merge-refs-target", ".github-pull-label"].flatMap((selector) =>
      [...header.querySelectorAll(selector)].map((node) => [selector, Math.round(box(node).left * 100) / 100, Math.round(box(node).width * 100) / 100]),
    ),
    rows: [...header.children].map((row) => Math.round(box(row).height * 100) / 100),
    tabBar: Math.round((box(container.querySelector(".tab-bar")).top - box(header).top) * 100) / 100,
  });
  // The pull request's Diff summary arrives with its comparison, in the header's last row,
  // held from first paint (mb-pb35). It is drawn by the diff plugin's own mountDiffSummary,
  // on a change set whose breakdown names five statuses, "2 A, 3 D, 30 M, 12 R, 12 C ·
  // +1,234 −3,423", its file count on the size line above ("Change Size Line"), so its
  // breakdown is cut short at the narrowest width: it moves nothing, keeps its row's height,
  // and starts on the header's
  // content edge. While its breakdown is cut short, its header's tooltip is its whole words,
  // and while it is whole there is none (A7 of review A on #470). It is measured on every
  // tab, by a flag of its own (A11 of review A on #470).
  let summaryMoves = null;
  const slot = header.querySelector(".github-pull-summary");
  if (change.summary && slot !== null) {
    const before = places();
    const rowBefore = Math.round(box(slot).height * 100) / 100;
    const diff = (window.__diff ??= await import("/diff/diff-view.js"));
    const kinds = [
      ...Array(2).fill("added"),
      ...Array(3).fill("deleted"),
      ...Array(30).fill("modified"),
      ...Array(12).fill("renamed"),
      ...Array(12).fill("copied"),
    ];
    const files = kinds.map((kind, at) => ({
      kind,
      ...(kind === "added"
        ? {}
        : { old: { path: (kind === "renamed" || kind === "copied" ? "old/f" : "src/f") + at + ".py" } }),
      ...(kind === "deleted" ? {} : { new: { path: "src/f" + at + ".py" } }),
      additions: 30,
      deletions: 90,
    }));
    const summary = diff.mountDiffSummary(
      slot,
      { manifest: { totals: { files: 59, additions: 1234, deletions: 3423, exact: true }, files } },
      mb,
      { changedFiles: window.MetabrowserChangedFilesTree, openFile() {} },
    );
    await frames();
    const after = places();
    const rows = (shape) => JSON.stringify({ rows: shape.rows, tabBar: shape.tabBar });
    const headerLeft = box(header).left + parseFloat(getComputedStyle(header).paddingLeft);
    const toggle = slot.querySelector(".diff-summary");
    const breakdown = slot.querySelector(".change-line-statuses");
    toggle?.dispatchEvent(new Event("pointerenter"));
    summaryMoves = {
      moved: rows(before) === rows(after) ? null : { before, after },
      rowBefore,
      rowAfter: Math.round(box(slot).height * 100) / 100,
      toggleHeight: toggle ? Math.round(box(toggle).height * 100) / 100 : null,
      left: Math.round((box(slot).left - headerLeft) * 100) / 100,
      text: toggle?.textContent ?? null,
      cut: breakdown !== null && breakdown.scrollWidth > breakdown.clientWidth,
      tip: toggle?.dataset.tipText ?? null,
    };
    summary.dispose();
    // Once a width: a change set five folders deep, opened in the header's last row, where
    // the tree steps in from its header one level at a time (mb-hi4l).
    window.__summaryIndentWidths ??= new Set();
    if (!window.__summaryIndentWidths.has(width)) {
      window.__summaryIndentWidths.add(width);
      const nested = diff.mountDiffSummary(slot, ${NESTED_SUMMARY}, mb, {
        changedFiles: window.MetabrowserChangedFilesTree,
        openFile() {},
      });
      await frames();
      summaryMoves.indent = await (${SUMMARY_INDENT})(slot);
      nested.dispose();
    }
  }
  // Tier 2's row strut holds .github-pull-meta at one metadata line's height (20 px)
  // across cold and settled headers; stack buttons live on line 1 in .github-pull-title-row
  // immediately beside View on GitHub at 24 px height / 16 px icon (mb-wzpf).
  const heldBy = header.querySelector(".github-pull-meta > .github-pull-stack-strut");
  const strutHeight = heldBy ? Math.round(box(heldBy).height * 100) / 100 : null;
  let chipMoves = null;
  if (change.stackChip && group) {
    const before = places();
    const layers = () => document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const stacks =
      change.stackChip === 2
        ? [
            { number: 286, pulls: [body.number - 3, body.number - 2, body.number - 1, body.number] },
            { number: 300, pulls: [body.number - 1, body.number] },
          ]
        : [{ number: 286, pulls: [body.number - 1, body.number, body.number + 1] }];
    const menus = stacks.map((stack) =>
      page.createStackMenu(stack, body.number, {
        link: () => document.createElement("a"),
        icon: layers(),
        currentTitle: "",
        named: change.stackChip === 2,
        titleNodes: mb.titleNodes,
        shortCommit: mb.shortCommit,
        onOpen() {},
        menus: mb.menus,
      }),
    );
    const titleRow = header.querySelector(".github-pull-title-row");
    const actionsEl = titleRow.querySelector(".github-pull-title-actions");
    const column = header.querySelector(".github-pull-stacks");
    column.hidden = false;
    column.replaceChildren(...menus.map((menu) => menu.element));
    await frames();
    const after = places();
    // Tier 2 (author + ages), Tier 3 (labels), and Tier 4 (branches) stay identical in height
    // and horizontal layout when stack chips arrive on line 1 beside View on GitHub.
    const metaBefore = before.parts.filter(([sel]) => sel !== ".github-pull-title");
    const metaAfter = after.parts.filter(([sel]) => sel !== ".github-pull-title");
    const r = (value) => Math.round(value * 100) / 100;
    const titleEl = header.querySelector(".github-pull-title-with-state");
    const numberEl = titleEl.querySelector(".github-pull-number");
    const numberRange = document.createRange();
    numberRange.selectNodeContents(numberEl);
    const numberRect = numberRange.getBoundingClientRect();
    const numberEnd = numberRect.right;
    const numberMid = numberRect.top + numberRect.height / 2;
    const contentEnd = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
    const endSlot = actionsEl.querySelector(".view-header-end");
    const actionsGap = parseFloat(getComputedStyle(actionsEl).columnGap) || 0;
    const expectedRight = endSlot && box(endSlot).width > 0 ? box(endSlot).left - actionsGap : contentEnd;
    const chipEnd = () => Math.max(...menus.map((menu) => box(menu.element).right));
    const ends = { number: r(chipEnd() - numberEnd), beforeCounterpart: r(chipEnd() - expectedRight) };
    const triggerBoxes = menus.map((menu) => box(menu.element.querySelector(".github-pull-stack-trigger")));
    const iconBoxes = menus.map((menu) => box(menu.element.querySelector(".github-pull-stack-icon svg")));
    const metaRowBefore = before.rows.slice(1);
    const metaRowAfter = after.rows.slice(1);
    const textRange = document.createRange();
    textRange.selectNodeContents(titleEl.querySelector(".github-pull-title-text"));
    const line1Rects = [...textRange.getClientRects()].filter(
      (rect) => rect.width > 0.5 && (rect.top + rect.bottom) / 2 < numberRect.bottom,
    );
    const line1Right = line1Rects.length > 0 ? Math.max(...line1Rects.map((rect) => rect.right)) : box(titleEl).left;
    chipMoves = {
      chips: stacks.length,
      metaMoved:
        JSON.stringify({ parts: metaBefore, rows: metaRowBefore }) ===
        JSON.stringify({ parts: metaAfter, rows: metaRowAfter })
          ? null
          : { before: { parts: metaBefore, rows: metaRowBefore }, after: { parts: metaAfter, rows: metaRowAfter } },
      chipShown: Math.min(...menus.map((menu) => shown(menu.element))),
      onTitleRow:
        actionsEl.parentElement === titleRow &&
        column.parentElement === actionsEl &&
        column.nextElementSibling === actionsEl.querySelector(".view-header-end") &&
        triggerBoxes.every((b) => Math.abs(b.top + b.height / 2 - numberMid) <= 2.5),
      triggerHeights: triggerBoxes.map((b) => r(b.height)),
      iconWidths: iconBoxes.map((b) => r(b.width)),
      overlap: r(line1Right - box(column).left),
      numberOverlap: r(numberEnd - box(column).left),
      titleTextWidth: r(box(titleEl.querySelector(".github-pull-title-text")).width),
      contentEnd: r(contentEnd),
      ends,
      chipWidth: r(box(column).width),
      positionCut: menus.some((menu) => {
        const position = menu.element.querySelector(".github-pull-stack-trigger > .github-pull-stack-position");
        return position !== null && position.scrollWidth > position.clientWidth;
      }),
    };
    // Its member menu heads its rows with the host's menu group, whose heading starts
    // on the rows' inset (docs/design-system.md, "Groups in a Menu"). A second menu of
    // the same stack is opened outside the header, through its disclosure, which
    // populates it on its toggle event, and removed again: the header's own menu stays
    // lazy, as the checks below expect.
    const probe = page.createStackMenu(
      { number: 286, pulls: [body.number - 1, body.number, body.number + 1] },
      body.number,
      { link: () => document.createElement("a"), icon: null, currentTitle: "", titleNodes: mb.titleNodes, onOpen() {}, menus: mb.menus },
    );
    const holder = document.createElement("div");
    holder.className = "github-pull-stacks";
    holder.style.position = "relative";
    document.body.append(holder);
    holder.append(probe.element);
    probe.element.open = true;
    await frames();
    const heading = probe.element.querySelector(".group-heading");
    const member = probe.element.querySelector(".github-pull-stack-member");
    const textLeft = (node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return range.getBoundingClientRect().left;
    };
    chipMoves.headingInset =
      heading && member
        ? Math.round(
            (textLeft(heading) - box(member).left - parseFloat(getComputedStyle(member).paddingLeft)) * 100,
          ) / 100
        : null;
    // A menu of one group: its heading names the menu, once, over its members.
    const menuElement = probe.element.querySelector(".github-pull-stack-menu");
    chipMoves.headingNamesMenu =
      heading !== null &&
      menuElement?.getAttribute("aria-labelledby") === heading.id &&
      !menuElement.hasAttribute("aria-label") &&
      !heading.parentElement.hasAttribute("role") &&
      heading.parentElement.contains(member);
    probe.dispose();
    holder.remove();
  }
  // The header's rows: its children. The View on GitHub button is in the title's row.
  const headerRows = [...header.children];
  const rows = headerRows.map((row) => ({
    row:
      row.tagName === "H1" || row.classList.contains("github-pull-title-row")
        ? "title"
        : [...row.classList].find((c) => c.startsWith("github-pull-")).slice(12),
    height: Math.round(box(row).height * 100) / 100,
  }));
  const meta = header.querySelector(".github-pull-meta");
  const labelsEl = header.querySelector(".github-pull-labels");
  const badge = labelsEl?.querySelector(".github-pull-state-slot > .github-pull-badge");
  const centre = (r) => r.top + r.height / 2;
  const heading = header.querySelector(".github-pull-title-with-state");
  const edges = (() => {
    if (!heading) return null;
    const left = box(header).left + parseFloat(getComputedStyle(header).paddingLeft);
    const right = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
    const icon = box(heading.querySelector(".github-pull-state-icon"));
    const range = document.createRange();
    range.selectNodeContents(heading.querySelector(".github-pull-title-text"));
    const rects = [...range.getClientRects()].filter((rect) => rect.width > 0.5 && rect.height > 0.5);
    const text = range.getBoundingClientRect();
    const numberRange = document.createRange();
    numberRange.selectNodeContents(heading.querySelector(".github-pull-number"));
    const number = numberRange.getBoundingClientRect();
    const grouped = [];
    for (const rect of rects) {
      const prev = grouped.find((line) => Math.abs(line.top - rect.top) < Math.min(line.height, rect.height) * 0.5);
      if (prev) {
        prev.left = Math.min(prev.left, rect.left);
        prev.right = Math.max(prev.right, rect.right);
      } else {
        grouped.push({ left: rect.left, right: rect.right, top: rect.top, height: rect.height });
      }
    }
    grouped.sort((a, b) => a.top - b.top);
    const r = (v) => Math.round(v * 100) / 100;
    const expectedGap = parseFloat(getComputedStyle(heading).paddingInlineStart) - icon.width;
    return {
      iconLeft: r(icon.left - left),
      textAfterIcon: r(text.left - icon.right),
      gap: r(expectedGap),
      numberRight: r(number.right - right),
      numberLeft: r(number.left),
      numberOverRow: meta ? r(number.right - box(meta).right) : null,
      numberBelowText: r(number.bottom - text.bottom),
      lineRights: grouped.map((line) => r(line.right)),
    };
  })();
  // Where each row shown starts and ends, from the header's top, and the header's one gap
  // between rows: the status line, while it has something to say, is one of the metadata
  // lines under the title, as tall as the author's row and one gap under the row before it,
  // with no empty labels row between (mb-2u08); with nothing to say it is not there (mb-ne91).
  const lines = headerRows
    .map((row, at) => ({
      row: rows[at].row,
      shown: !row.hidden,
      top: Math.round((box(row).top - box(header).top) * 100) / 100,
      bottom: Math.round((box(row).bottom - box(header).top) * 100) / 100,
    }))
    .filter((each) => each.shown)
    .map(({ shown, ...each }) => each);
  const r2 = (value) => Math.round(value * 100) / 100;
  // The status line's remedy, Retry or Fetch, first among its offers, a line tall (mb-ablv).
  const remedy = header.querySelector(".github-pull-status-end > .github-pull-remedy");
  const contentEdge = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
  // Only progress or an issue needs a note beside the author's sentence.
  const lead = header.querySelector(".github-pull-meta-lead");
  const note = header.querySelector(".github-pull-note");
  const noteText = note?.querySelector(".github-pull-freshness") ?? null;
  // Beside the sentence the note is whole or out of view, dot and all, and while it is in
  // view the login and the sentence keep their natural widths: the width each lays out to
  // alone, at max-content, beside the width it has (A2 of review A on #506).
  const natural = (node) => {
    const probe = node.cloneNode(true);
    probe.style.cssText = "position: absolute; visibility: hidden; width: max-content; min-width: 0; max-width: none";
    node.parentElement.append(probe);
    const width = box(probe).width;
    probe.remove();
    return r2(width);
  };
  const inView = (node) =>
    node !== null && lead !== null && !node.hidden && box(node).height > 0 &&
    box(node).top < box(lead).bottom - 0.5 && box(node).bottom > box(lead).top + 0.5 && shown(node) > 0;
  const login = header.querySelector(".github-pull-meta-details .github-pull-author");
  const action = header.querySelector(".github-pull-meta-details > .github-pull-action");
  const sep = header.querySelector(".github-pull-note-sep");
  const leadShape = lead === null ? null : {
    said: noteText?.textContent ?? null,
    hidden: note?.hidden ?? true,
    held: noteText?.classList.contains("github-pull-freshness-held") ?? false,
    // The width "GitHub rate limit" takes in the note's own type: a cut hold keeps at least
    // that much of its text (C4 of review C on #506).
    holdFloor: (() => {
      if (noteText === null) return null;
      const probe = noteText.cloneNode(false);
      probe.style.cssText = "position: absolute; visibility: hidden; width: max-content";
      probe.textContent = "GitHub rate limit";
      noteText.parentElement.append(probe);
      const width = box(probe).width;
      probe.remove();
      return r2(width);
    })(),
    inView: inView(note),
    dotInView: sep !== null && inView(sep),
    textWidth: noteText ? r2(box(noteText).width) : null,
    cut: noteText !== null && noteText.scrollWidth > noteText.clientWidth,
    tip: (() => {
      if (noteText === null) return null;
      noteText.dispatchEvent(new Event("pointerenter"));
      return noteText.dataset.tipText ?? null;
    })(),
    sentence: action !== null && action.offsetParent !== null,
    login: login ? { width: r2(box(login).width), natural: natural(login) } : null,
    action: action ? { width: r2(box(action).width), natural: natural(action) } : null,
  };
  // Dedicated comments tally row (mb-2zzb): sits directly above .github-pull-size in primary
  // text ink (--text) with the inline comment icon and bold .summary-number.
  const commentsEl = header.querySelector(".github-pull-comments");
  const sizeEl = header.querySelector(".github-pull-size");
  const commentsLink = commentsEl?.querySelector("a.github-comment-count-link") ?? null;
  const commentsNum = commentsLink?.querySelector(".summary-number") ?? null;
  const commentsRow =
    commentsEl === null || commentsEl.hidden
      ? null
      : {
          populated: commentsLink !== null,
          visible: commentsEl.offsetParent !== null,
          aboveSize: sizeEl === null ? true : box(commentsEl).bottom <= box(sizeEl).top + 0.5,
          linkColor: commentsLink ? getComputedStyle(commentsLink).color : null,
          textColor: getComputedStyle(header).color,
          numWeight: commentsNum ? Number(getComputedStyle(commentsNum).fontWeight) : null,
          hasIcon: Boolean(commentsLink?.querySelector(".github-inline-meta-icon > svg")),
        };
  // Tier 3 readiness slot: always renders its full legible badge alongside the state badge
  // and labels on the wrapping chip row, sized naturally with no invisible sizers.
  const readinessSlot = header.querySelector(".github-pull-labels .github-pull-readiness-slot");
  const labelOf = (chip) => [...chip.childNodes].find((node) => node.nodeType === Node.TEXT_NODE);
  const readiness = (() => {
    if (readinessSlot === null) return null;
    const shownBadge = readinessSlot.querySelector(".github-pull-readiness-link .github-pull-badge");
    const said = labelOf(shownBadge).data;
    const labels = [...readinessSlot.querySelectorAll(".github-pull-badge-sizer")].map(
      (sizer) => sizer.textContent,
    );
    const natural = (label) => {
      const probe = shownBadge.cloneNode(true);
      labelOf(probe).data = label;
      probe.style.cssText = "position:absolute;visibility:hidden;width:max-content";
      document.body.append(probe);
      const measuredWidth = probe.getBoundingClientRect().width;
      probe.remove();
      return measuredWidth;
    };
    const naturalWidth = r2(natural(said));
    return {
      said,
      labels: labels.length,
      slot: r2(box(readinessSlot).width),
      height: r2(box(shownBadge).height),
      natural: naturalWidth,
    };
  })();
  // Tier 3 readiness sweep across widths (change.sweep, the "readiness" part): full legible
  // badge at every viewport width with matching chip height and zero overflow.
  let readinessSweep = null;
  if (change.sweep && readinessSlot !== null) {
    const row = header.querySelector(".github-pull-labels");
    const link = readinessSlot.querySelector(".github-pull-readiness-link");
    const shownBadge = link.querySelector(".github-pull-badge");
    const said = () => JSON.stringify([
      link.getAttribute("href"),
      link.getAttribute("aria-label"),
      link.dataset.tipText ?? null,
      link.getAttribute("aria-description"),
    ]);
    const widths = [];
    for (const each of change.sweep.widths) {
      pane.style.width = each + "px";
      await frames();
      const rowRight = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
      widths.push({
        width: each,
        row: r2(box(row).width),
        said: said(),
        fullShown: getComputedStyle(shownBadge).display !== "none" && shown(shownBadge) >= 0.99,
        slot: r2(box(readinessSlot).width),
        badgeHeight: r2(box(shownBadge).height),
        stateHeight: badge ? r2(box(badge).height) : null,
        pastRight: r2(box(readinessSlot).right - rowRight),
      });
    }
    const vocabulary = await import("/github/pull-readiness.js");
    const verdicts = [];
    for (const each of change.sweep.verdictWidths) {
      pane.style.width = each + "px";
      await frames();
      const rowRight = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
      const overflows = [];
      for (const verdict of Object.keys(vocabulary.VERDICT_GLYPHS)) {
        for (const label of vocabulary.SLOT_LABELS) {
          const shown = { verdict, tone: "attention", label };
          link.replaceChildren(vocabulary.readinessBadge(shown));
          if (box(readinessSlot).right > rowRight + 0.5) {
            overflows.push({ verdict, label, right: r2(box(readinessSlot).right - rowRight) });
          }
        }
      }
      link.replaceChildren(shownBadge);
      verdicts.push({
        width: each,
        cases: Object.keys(vocabulary.VERDICT_GLYPHS).length * vocabulary.SLOT_LABELS.length,
        overflows,
      });
    }
    pane.style.width = width + "px";
    readinessSweep = { widths, verdicts };
  }
  const result = {
    baselines: (() => {
      const baseline = ${textBaseline.toString()};
      const pairs = [];
      const authorEl = header.querySelector(".github-pull-meta .github-pull-author");
      const agesEl = header.querySelector(".github-pull-meta .github-pull-ages");
      if (authorEl && agesEl && box(agesEl).width > 0) {
        pairs.push({ where: "author and ages", chip: baseline(authorEl), text: baseline(agesEl) });
      }
      const state = header.querySelector(".github-pull-labels .github-pull-state-slot > .github-pull-badge");
      const ready = header.querySelector(".github-pull-labels .github-pull-readiness-link > .github-pull-badge");
      if (state && ready && box(ready).height > 0 && Math.abs(box(state).top - box(ready).top) <= 1) {
        pairs.push({ where: "state and readiness", chip: baseline(state), text: baseline(ready) });
      }
      const firstLabel = header.querySelector(".github-pull-labels .github-pull-label");
      if (state && firstLabel && Math.abs(box(state).top - box(firstLabel).top) <= 1) {
        pairs.push({ where: "state and label", chip: baseline(state), text: baseline(firstLabel) });
      }
      for (const line of container.querySelectorAll(".github-pull-checks li, .github-pull-verdict, .github-pull-requirements > li")) {
        const chip = line.querySelector(".github-pull-badge");
        const words = [...line.children].find((child) => child !== chip && !child.classList.contains("github-pull-required"));
        if (chip && words && box(chip).top < box(words).bottom && box(words).top < box(chip).bottom) {
          pairs.push({ where: line.className || line.parentElement.className, chip: baseline(chip), text: baseline(words) });
        }
      }
      return pairs.length > 0 ? { pairs } : null;
    })(),
    edges,
    commentsRow,
    browseLayout,
    readiness,
    readinessSweep,
    header: Math.round(box(header).height * 100) / 100,
    tabBar: Math.round(box(container.querySelector(".tab-bar")).top - box(header).top),
    rows,
    lines,
    rowGap: parseFloat(getComputedStyle(header).rowGap),
    bottomPadding: parseFloat(getComputedStyle(header).paddingBottom),
    contentPadding: parseFloat(getComputedStyle(header).getPropertyValue("--content-padding-y")),
    // The page's one gap under a title, before its first metadata line (mb-wcbc).
    titleGap: parseFloat(getComputedStyle(header).getPropertyValue("--page-title-gap")),
    // How many labels the record names, or null while there is no record.
    recordLabels: body.record ? body.record.pull.labels.length : null,
    // No Refresh of the page's own on the row of ages or anywhere in the header (mb-ablv).
    pageRefresh: header.querySelector(".github-pull-refresh") !== null,
    remedy: remedy
      ? {
          label: remedy.textContent,
          height: r2(box(remedy).height),
          first: remedy === remedy.parentElement.firstElementChild,
          // Whole, and inside the content edge.
          whole: remedy.scrollWidth <= remedy.clientWidth + 0.5,
          rightEdge: r2(box(remedy).right - contentEdge),
          statusHeight: r2(box(remedy.closest(".github-pull-status")).height),
        }
      : null,
    lead: leadShape,
    statusShown: !header.querySelector(".github-pull-status").hidden,
    meta: meta ? Math.round(box(meta).height * 100) / 100 : null,
    metaLead: lead ? Math.round(box(lead).height * 100) / 100 : null,
    agesRowHeight: meta ? Math.round(box(meta).height * 100) / 100 : null,
    strut: strutHeight,
    // The offers drawn where a reader sees them: laid out, with some of each in view.
    offers: [...header.querySelectorAll(".github-pull-offer")].filter(
      (offer) => box(offer).height > 0 && shown(offer) > 0,
    ).length,
    mergeShown,
    chipMoves,
    summaryMoves,
    // How far any of the header's content ends past its content box, where it is not
    // clipped by a box that cuts it short, and which element it is; and the pane's own
    // sideways scroll.
    ...(() => {
      const edge = box(header).right - parseFloat(getComputedStyle(header).paddingRight);
      let past = 0;
      let culprit = null;
      for (const node of header.querySelectorAll("*")) {
        let right = box(node).right;
        for (let up = node.parentElement; up && up !== header; up = up.parentElement) {
          if (getComputedStyle(up).overflowX !== "visible") {
            right = Math.min(right, box(up).right);
          }
        }
        if (right - edge > past) {
          past = right - edge;
          culprit = node.className || node.tagName;
        }
      }
      return { pastHeader: Math.round(past * 100) / 100, culprit };
    })(),
    paneScrolls: pane.scrollWidth > pane.clientWidth,
    // Each label chip's computed colors and box, and the neutral chip's tokens in this
    // theme: --muted and --border, read from a probe that is painted with them.
    branchChipHeights: [...header.querySelectorAll(".merge-refs .git-ref")].map(
      (chip) => box(chip).height,
    ),
    statusBadgeHeight: badge ? box(badge).height : null,
    labels: [...header.querySelectorAll(".github-pull-label")].map((chip) => {
      const style = getComputedStyle(chip);
      // A baseline-aligned marker measures the capital band independently of its line box.
      const cap = document.createElement("span");
      cap.style.cssText = "display:inline-block;width:0;height:1cap;vertical-align:baseline";
      chip.append(cap);
      const capOffset = centre(box(cap)) - centre(box(chip));
      cap.remove();
      return {
        name: chip.textContent,
        color: chip.dataset.color ?? null,
        properties: chip.getAttribute("style"),
        tip: chip.getAttribute("data-tip-text"),
        background: style.backgroundColor,
        text: style.color,
        border: style.borderTopColor,
        box: [
          style.fontSize, style.paddingTop, style.paddingRight, style.paddingBottom, style.paddingLeft,
          style.borderTopWidth, style.borderTopLeftRadius, Math.round(box(chip).height * 100) / 100,
        ].join(" "),
        height: box(chip).height,
        capOffset,
        left: Math.round(box(chip).left * 100) / 100,
        width: Math.round(box(chip).width * 100) / 100,
      };
    }),
    neutral: (() => {
      const probe = document.createElement("span");
      probe.style.color = "var(--muted)";
      probe.style.border = "1px solid var(--border)";
      header.append(probe);
      const style = getComputedStyle(probe);
      const tokens = { text: style.color, border: style.borderTopColor };
      probe.remove();
      return tokens;
    })(),
  };
  handle.dispose();
  delete document.documentElement.dataset.theme;
  return result;
}`;

// A record that has not arrived, records still loading, loaded, merged, closed, stale, with
// the checkout on its head, with each offer the status row can draw, and held by a rate
// limit, and a loaded one with no labels, as the merged record has none. A failure is let
// wrap its status row, so it is not among them.
const RATE_LIMITED = {
  outcome: "rate_limited",
  message: null,
  reset_at: "2099-01-01T00:00:00Z",
  at: "2026-09-17T12:30:00Z",
};
const RECORDS = [
  ["absent", {}],
  ["pending", {}],
  ["current", {}],
  ["merged", {}],
  ["closed", {}],
  ["stale", {}],
  ["on_head", {}],
  ["followed_head", {}],
  ["on_head", { checkoutAtHead: true }],
  ["current", { lastRefresh: RATE_LIMITED }],
  ["current", { lastRefresh: RATE_LIMITED, liftSoon: true }],
  ["current", { avatar: true }],
  ["current", { longTitle: true }],
  ["current", { longNames: true }],
  ["current", { longNames: true, avatar: true }],
  ["merged", { longNames: true, avatar: true }],
  ["current", { noLabels: true }],
];
// In the page: the Diff summary's row while the page waits for its comparison, and as it
// arrives or fails (mb-onr2). The page is the production one, its diff view a stand-in whose
// prefetch is a read the session answers and whose summary is the diff plugin's own
// mountDiffSummary, as the plugin's summary draws it. The row holds the shell's pending
// placeholder, `.tally-pending`, after the quiet period, and the summary takes its place
// moving nothing; a read that fails leaves the row empty, at its height.
const SUMMARY_WAIT = `async (width, theme, outcome, change = null) => {
  const recorded = window.__recorded ??= await (await fetch("/fixtures.json")).json();
  const page = window.__page ??= await import("/github/pull-page.js");
  const diff = (window.__diff ??= await import("/diff/diff-view.js"));
  const body = structuredClone(recorded.current.body);
  // Each run reads a comparison of its own. The page keeps what it read of a comparison for
  // the document, by its route (comparison-prefetch.js, documentComparisons), so a run
  // under an earlier run's route would draw that run's summary at once, with no wait.
  window.__summaryRuns = (window.__summaryRuns ?? 0) + 1;
  body.comparison_route = "/summary-wait/" + window.__summaryRuns;
  document.documentElement.dataset.theme = theme;
  window.fetch = async () => new Response(null, { status: 304 });
  history.replaceState(null, "", "/pull/" + body.number);
  const pane = document.getElementById("preview-pane");
  pane.style.width = width + "px";
  const container = document.createElement("div");
  pane.replaceChildren(container);
  const mb = window.metabrowser;
  let answer = null;
  const read = new Promise((resolve, reject) => {
    answer = { resolve, reject };
  });
  // The change set: by default, the reader's three statuses; *change* names others, as
  // [[kind, files], ...] and its line totals.
  const statuses = change?.kinds ?? [["added", 2], ["deleted", 3], ["modified", 30]];
  const kinds = statuses.flatMap(([kind, many]) => Array(many).fill(kind));
  const files = kinds.map((kind, at) => ({
    kind,
    ...(kind === "added" ? {} : { old: { path: "src/f" + at + ".py" } }),
    ...(kind === "deleted" ? {} : { new: { path: "src/f" + at + ".py" } }),
    additions: 30,
    deletions: 90,
  }));
  const lines = change?.lines ?? [1234, 3423];
  const comparison = { manifest: { totals: { files: kinds.length, additions: lines[0], deletions: lines[1], exact: true }, files } };
  // For "brief", the cached changed-files list of the same change set, which the page draws
  // as the brief line in the row while the comparison is read (mb-z8ea).
  if (outcome === "brief") {
    const summary = {
      number: body.number,
      state: "listed",
      reason: null,
      listing: false,
      listed_from: "comparison",
      generation: "brief-" + window.__summaryRuns,
      head: body.record.comparison.head,
      base: body.record.comparison.base,
      base_ref: null,
      files: kinds.length,
      additions: lines[0],
      deletions: lines[1],
      exact: true,
      // In a pull request's words, which the list is kept in: GitHub's "removed".
      statuses: statuses.map(([status, count]) => ({ status: status === "deleted" ? "removed" : status, count })),
    };
    window.fetch = async (route) =>
      String(route).startsWith("/api/plugin/github/pull-files-summary?")
        ? new Response(JSON.stringify({ source: body.source, rows: [summary] }), { status: 200, headers: { "content-type": "application/json" } })
        : new Response(null, { status: 304 });
  }
  const view = {
    prefetch: () => read,
    summary: async (slot, ctx) =>
      diff.mountDiffSummary(slot, ctx.raw, mb, { changedFiles: window.MetabrowserChangedFilesTree, openFile() {} }),
  };

  // A revisit opens the pull request whose comparison last arrived again, in this document
  // (mb-neg9): the page draws its summary from the comparison it kept, and reads nothing.
  // Its summary waits for the shared tree as the diff plugin's own does, which a loaded
  // bundle answers from a resolved promise (asset-loader.js, ensureAsset). Each frame from
  // the mount until the record's title is painted says what the row held, and the row's
  // mutations say whether the placeholder was put in it at all.
  if (outcome === "arrives") {
    window.__summaryArrived = body.comparison_route;
  } else if (outcome === "revisit") {
    body.comparison_route = window.__summaryArrived;
    const drawSummary = view.summary;
    view.summary = async (slot, ctx) => {
      await Promise.resolve().then(() => window.MetabrowserChangedFilesTree);
      return drawSummary(slot, ctx);
    };
  }
  let reads = 0;
  const readOnce = view.prefetch;
  view.prefetch = () => {
    reads += 1;
    return readOnce();
  };
  let placeholderPlaced = false;
  const placements = new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node.nodeType === 1 && (node.matches(".github-pull-summary-pending, .tally-pending") || node.querySelector(".tally-pending"))) {
          placeholderPlaced = true;
        }
      }
    }
  });
  placements.observe(container, { childList: true, subtree: true });
  const seenFrames = [];
  const recordPainted = new Promise((resolve) => {
    const look = () => {
      const row = container.querySelector(".github-pull-summary");
      const title = container.querySelector(".github-pull-header h1")?.textContent?.trim() ?? "";
      seenFrames.push({
        title: title !== "",
        summary: row?.querySelector(".diff-summary") != null,
        placeholder: row?.querySelector(".tally-pending") != null,
      });
      if (title !== "" || seenFrames.length >= 30) {
        resolve(seenFrames);
      } else {
        requestAnimationFrame(look);
      }
    };
    requestAnimationFrame(look);
  });
  const handle = page.mountPullPage(
    container,
    { number: body.number, tab: "", reader: { initial: { etag: null, body }, fetchAfterMs: 60000 } },
    {
      createLoadingProgress: mb.createLoadingProgress,
      transitionLiveComparison: mb.transitionLiveComparison,
      errors: mb.errors,
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      ensureAsset: async () => {},
      whenIdle: (callback) => {
        const id = setTimeout(callback, 0);
        return () => clearTimeout(id);
      },
      ensureKindAssets: async () => {},
      loadChangedFilesTree: async () => window.MetabrowserChangedFilesTree,
      getRegisteredView: () => view,
      decorateExternalLink: mb.decorateExternalLink,
      // The link card's SDK methods, which the page calls as it draws, replaces, and puts
      // away its texts (static/plugin-sdk-views.js).
      previewLink: mb.previewLink,
      forgetPreview: mb.forgetPreview,
      disposePreviews: mb.disposePreviews,
      refChip: mb.refChip,
      refChipHtml: mb.refChipHtml,
      mergeRefs: mb.mergeRefs,
      mountRefMenus: mb.mountRefMenus,
      actorIdentity: mb.actorIdentity,
      titleNodes: mb.titleNodes,
      shortCommit: mb.shortCommit,
      countPartsNodes: mb.countPartsNodes,
      changeLine: mb.changeLine,
      changeLineNodes: mb.changeLineNodes,
      formatInteger: mb.formatInteger,
      ...(${agesFrom})(document, () => ({ label: "now", className: "age" })),
      formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
      formatInteger: (value) => Number(value).toLocaleString("en-US"),
      navigation: { href: () => "/view/" },
      sourceKind: () => "filesystem",
      icons: { toggle: "" },
    },
  );
  await Promise.resolve();
  if (outcome === "revisit") {
    const painted = await recordPainted;
    placements.disconnect();
    handle.dispose();
    delete document.documentElement.dataset.theme;
    return { revisit: { frames: painted, reads, placeholderPlaced } };
  }
  placements.disconnect();
  const header = container.querySelector(".github-pull-header");
  const row = header.querySelector(".github-pull-summary");
  const round = (value) => Math.round(value * 100) / 100;
  const box = (node) => node.getBoundingClientRect();
  const wrapper = () => row.querySelector(".github-pull-summary-pending");
  // The text a line shows: without the words only a screen reader is told.
  const seenText = (node) => {
    const copy = node.cloneNode(true);
    for (const hidden of copy.querySelectorAll(".visually-hidden, .diff-summary-chevron")) hidden.remove();
    return copy.textContent;
  };
  // Inside the quiet period: the placeholder is in the row and not yet seen.
  const quiet = wrapper() ? getComputedStyle(wrapper()).visibility : null;
  await document.fonts.ready;
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const delay = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--loading-state-delay"));
  await new Promise((resolve) => setTimeout(resolve, delay * 2));
  await frames();
  const contentLeft = box(header).left + parseFloat(getComputedStyle(header).paddingLeft);
  // The header's rows. The View on GitHub button is in the title's row.
  const places = () => ({
    rows: [...header.children].map((child) => [
      child.tagName === "H1" || child.classList.contains("github-pull-title-row")
        ? "title"
        : [...child.classList].find((c) => c.startsWith("github-pull-")).slice(12),
      round(box(child).top - box(header).top),
      round(box(child).height),
    ]),
    tabBar: round(box(container.querySelector(".tab-bar")).top - box(header).top),
  });
  const block = row.querySelector(".tally-pending");
  const probe = document.createElement("span");
  probe.style.background = "var(--tally-skeleton-bg)";
  header.append(probe);
  const skeleton = getComputedStyle(probe).backgroundColor;
  probe.remove();
  const waiting = {
    quiet,
    shown: block ? getComputedStyle(block).visibility : null,
    pulse: block ? getComputedStyle(block).animationName : null,
    ground: block ? getComputedStyle(block).backgroundColor === skeleton : false,
    left: block ? round(box(block).left - contentLeft) : null,
    width: block ? round(box(block).width) : null,
    height: block ? round(box(block).height) : null,
    em: block ? round(parseFloat(getComputedStyle(block).fontSize)) : null,
    centre: block ? round((box(block).top + box(block).bottom) / 2 - (box(row).top + box(row).bottom) / 2) : null,
    row: round(box(row).height),
    metadataRow: round(box(header.querySelector(".github-pull-meta")).height),
    places: places(),
    brief: (() => {
      const line = row.querySelector(".github-pull-summary-brief");
      const words = line?.querySelector(".change-line");
      if (!line || !words) return null;
      const range = document.createRange();
      range.selectNodeContents(line);
      return {
        text: seenText(line),
        wordsLeft: round(box(words).left - contentLeft),
        wordsTop: round(box(words).top - box(row).top),
        textRight: round(range.getBoundingClientRect().right - contentLeft),
        em: round(parseFloat(getComputedStyle(line).fontSize)),
      };
    })(),
  };
  if (outcome === "fails") {
    answer.reject(new Error("refused"));
  } else {
    answer.resolve(comparison);
  }
  const deadline = performance.now() + 5000;
  const settled = () =>
    outcome === "fails" ? row.querySelector(".tally-pending") === null : row.querySelector(".diff-summary") !== null;
  while (!settled() && performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  await frames();
  const summary = row.querySelector(".diff-summary");
  const chevron = row.querySelector(".diff-summary-chevron svg, .diff-summary-chevron");
  const words = row.querySelector(".change-line");
  const arrived = {
    placeholder: row.querySelector(".tally-pending") !== null,
    summary: summary !== null,
    children: row.children.length,
    row: round(box(row).height),
    places: places(),
    toggleLeft: summary ? round(box(summary).left - contentLeft) : null,
    chevronLeft: chevron ? round(box(chevron).left - contentLeft) : null,
    wordsLeft: words ? round(box(words).left - contentLeft) : null,
    wordsTop: words ? round(box(words).top - box(row).top) : null,
    text: summary ? seenText(summary) : null,
    width: summary ? round(box(summary).width) : null,
    em: summary ? round(parseFloat(getComputedStyle(summary).fontSize)) : null,
    label: summary ? summary.getAttribute("aria-label") : null,
    textRight: (() => {
      if (!summary) return null;
      const range = document.createRange();
      range.selectNodeContents(summary);
      return round(range.getBoundingClientRect().right - contentLeft);
    })(),
    statusesVerticalClip: (() => {
      const statuses = summary?.querySelector(".change-line-statuses");
      if (!statuses) return null;
      const sb = box(statuses);
      const range = document.createRange();
      range.selectNodeContents(statuses);
      const tb = range.getBoundingClientRect();
      return {
        topClearance: round(tb.top - sb.top),
        bottomClearance: round(sb.bottom - tb.bottom),
      };
    })(),
  };
  handle.dispose();
  delete document.documentElement.dataset.theme;
  return { waiting, arrived };
}`;
// Change sets of one status, from the shortest summary to a longer one, which the pending
// placeholder is sized from (`.github-pull-summary-pending` in github/styles.css; mb-vb51).
const ONE_STATUS = [
  { kinds: [["modified", 1]], lines: [3, 1] },
  { kinds: [["modified", 8]], lines: [120, 30] },
];
// The placeholder's width in em of its type, as its rule sets it, `min(100%, 7em)`.
const PENDING_EM = 7;

// In the page: a pull request page mounted with no record in hand, as a direct load or a
// reload mounts it, whose pull read the session answers (docs/design-system.md, "Layout").
// The quiet period is set long, so where it ends is the session's to say: it finishes the
// hold's animation itself before the read for `slow`. For `held` the description's Markdown
// never answers, so the conversation's first paint stays held while the header lands with
// its record. Every frame from the mount to the landing is read: whether the header and the
// tab column show, the cold header or the record's, where the tab bar is against the same
// record mounted in hand, and what the Diff summary's row holds. Its placeholder's own
// reveal, the same quiet period's (`.mb-delayed-loading`), ends with it. A `seeded` page
// has the Pulls tab's row for its pull request in hand, as the list notes it
// (`noteListed`), so its cold header is titled as the record will be; the note outlives the
// mount, so the seeded landings run last.
const COLD_LANDING = `async (width, labelled, outcome, seeded) => {
  const recorded = window.__recorded ??= await (await fetch("/fixtures.json")).json();
  const page = window.__page ??= await import("/github/pull-page.js");
  const states = window.__states ??= await import("/github/pull-state.js");
  const body = structuredClone(recorded.current.body);
  const holder = body.record?.same_as;
  if (holder !== undefined) {
    body.record = structuredClone(recorded[holder].body.record);
  }
  if (!labelled) {
    body.record.pull.labels = [];
  }
  if (seeded) {
    const pull = body.record.pull;
    states.noteListed("https://github.com/octo/demo", "all", [
      { number: body.number, state: states.displayState(pull), updatedAt: pull.updated_at, title: pull.title },
    ]);
  }
  const realFetch = window.__realFetch ??= window.fetch;
  const pane = document.getElementById("preview-pane");
  pane.style.width = width + "px";
  const mb = window.metabrowser;
  const deps = {
    createLoadingProgress: mb.createLoadingProgress,
    errors: mb.errors,
    perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
    ensureAsset: async () => {},
    whenIdle: mb.whenIdle,
    ensureKindAssets: async () => {},
    loadChangedFilesTree: async () => {},
    getRegisteredView: () => null,
    decorateExternalLink: mb.decorateExternalLink,
    // The link card's SDK methods, which the page calls as it draws, replaces, and puts
    // away its texts (static/plugin-sdk-views.js).
    previewLink: mb.previewLink,
    forgetPreview: mb.forgetPreview,
    disposePreviews: mb.disposePreviews,
    refChip: mb.refChip,
    refChipHtml: mb.refChipHtml,
    mergeRefs: mb.mergeRefs,
    mountRefMenus: mb.mountRefMenus,
    actorIdentity: mb.actorIdentity,
    titleNodes: mb.titleNodes,
    shortCommit: mb.shortCommit,
    countPartsNodes: mb.countPartsNodes,
    ...(${agesFrom})(document, () => ({ label: "now", className: "age" })),
    formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
    formatInteger: (value) => Number(value).toLocaleString("en-US"),
    navigation: { href: () => "/view/" },
    sourceKind: () => "filesystem",
    icons: { toggle: "" },
  };
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const round = (value) => Math.round(value * 100) / 100;
  const tabBarOf = (container) =>
    round(container.querySelector(".tab-bar").getBoundingClientRect().top - container.getBoundingClientRect().top);
  history.replaceState(null, "", "/pull/" + body.number);
  window.fetch = async () => new Response(null, { status: 304 });
  // The same record mounted in hand: where its tab bar is.
  const inHand = document.createElement("div");
  pane.replaceChildren(inHand);
  const opened = page.mountPullPage(inHand, { number: body.number, tab: "", reader: { initial: { etag: null, body }, fetchAfterMs: 60000 } }, deps);
  await document.fonts.ready;
  await frames();
  const landsAt = tabBarOf(inHand);
  const inHandTitle = round(inHand.querySelector(".github-pull-title-row").getBoundingClientRect().height);
  opened.dispose();
  document.documentElement.style.setProperty("--loading-state-delay", "60s");
  let answer = null;
  const read = new Promise((resolve) => {
    answer = resolve;
  });
  window.fetch = async (route) => {
    const url = String(route);
    if (url.startsWith("/api/plugin/github/pull?")) {
      await read;
      return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
    }
    if (outcome === "held" && url.startsWith("/api/plugin/github/pull-markdown")) {
      return new Promise(() => {});
    }
    return new Response(null, { status: 304 });
  };
  const container = document.createElement("div");
  pane.replaceChildren(container);
  const handle = page.mountPullPage(container, { number: body.number, tab: "", reader: null }, deps);
  const header = container.querySelector(".github-pull-header");
  const column = () => container.querySelector(".tab-bar")?.parentElement ?? null;
  const seen = [];
  const look = (step) => {
    const tabColumn = column();
    const state = {
      step,
      header: getComputedStyle(header).opacity,
      column: tabColumn ? getComputedStyle(tabColumn).opacity : null,
      cold: header.classList.contains("github-pull-cold"),
      // The cold title the Pulls tab's row titles, the record's shape, or "Pull request #7".
      seeded: header.querySelector("h1")?.classList.contains("github-pull-title-with-state") ?? false,
      title: round(header.querySelector(".github-pull-title-row")?.getBoundingClientRect().height ?? 0),
      tabBar: tabColumn ? tabBarOf(container) : null,
      live: tabColumn ? [...tabColumn.querySelectorAll(".tab-btn")].map((link) => link.checkVisibility({ visibilityProperty: true }) && !link.closest("[inert]")) : [],
      // The Diff summary's row: its pending placeholder from first paint (mb-30dz), and
      // whether its quiet period is over.
      pending: (() => {
        const placeholder = header.querySelector(".github-pull-summary > .github-pull-summary-pending");
        return placeholder === null ? "none" : getComputedStyle(placeholder).visibility;
      })(),
    };
    seen.push(state);
    return state;
  };
  // The quiet period's end: the hold's animation, run to its end.
  const quietEnds = () => {
    const placeholder = header.querySelector(".github-pull-summary-pending");
    for (const part of [header, column(), placeholder]) {
      for (const animation of part?.getAnimations() ?? []) {
        animation.finish();
      }
    }
  };
  let sampling = true;
  const sample = () => {
    if (sampling) {
      look("frame");
      requestAnimationFrame(sample);
    }
  };
  requestAnimationFrame(sample);
  await frames();
  const before = look("before the read");
  if (outcome === "slow") {
    quietEnds();
    await frames();
  }
  const shownCold = look("the read on its way");
  answer();
  const deadline = performance.now() + 5000;
  while (performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 5));
    if (!look("landing").cold) {
      break;
    }
  }
  await frames();
  sampling = false;
  const landed = look("landed");
  // A held landing's conversation is still out of sight, waiting for its Markdown.
  const bodyHeld =
    container.querySelector(".github-pull-body")?.classList.contains("github-pull-body-holding") ?? null;
  // Whether the record's title keeps the cold title's two lines (the held class).
  const held = header.classList.contains("github-pull-title-held");
  handle.dispose();
  document.documentElement.style.removeProperty("--loading-state-delay");
  window.fetch = realFetch;
  return {
    landsAt,
    inHandTitle,
    held,
    before,
    shownCold,
    landed,
    bodyHeld,
    coldShown: seen.filter((state) => state.cold && Number(state.header) > 0).length,
    halfShown: seen.filter((state) => state.header !== state.column && state.column !== null).length,
    tabBarsShown: [...new Set(seen.filter((state) => Number(state.header) > 0).map((state) => state.tabBar))],
  };
}`;

// The View on GitHub button beside the pull request's title (mb-4wqh;
// docs/design-system.md, "View on GitHub"), drawn by the SDK's `mountCounterpart` from what
// `GET /api/counterpart` answers, here a stand-in answer for the page's address, which
// tests/golden/cli-api-counterpart.tryscript.md pins. Read: where the button is in the page,
// and where it would be over a held second line, its size, where the title's text and
// number end, and the inks and fills of its parts and frame, beside the tokens each should
// resolve to in this theme, read from a probe painted with them. The reading column is the
// width the server gives a page by default, *maxChars* characters (`--doc-max-chars`), so a
// wide pane's column ends short of the header's end. The page stays mounted, in `window.__counterpart`, so the pointer can be
// put on the chevron; COUNTERPART_HOVERED reads it there and COUNTERPART_DONE unmounts it.
const COUNTERPART = `async (width, theme, longTitle, maxChars) => {
  const recorded = window.__recorded ??= await (await fetch("/fixtures.json")).json();
  const page = window.__page ??= await import("/github/pull-page.js");
  const body = structuredClone(recorded.current.body);
  const holder = body.record?.same_as;
  if (holder !== undefined) {
    body.record = structuredClone(recorded[holder].body.record);
  }
  // A title of two lines and more, cut short at two.
  if (longTitle) {
    body.record.pull.title = "Decide every region's box at first paint, so nothing that arrives later moves the tab bar, a stack, a label, or a Refresh";
  }
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.setProperty("--doc-max-chars", String(maxChars));
  const url = "https://github.com/octo/demo/pull/" + body.number;
  window.fetch = async (address) =>
    String(address).startsWith("/api/counterpart?")
      ? Response.json({
          page: "/pull/" + body.number,
          counterpart: { provider: "github", label: "View on GitHub", url },
          reason: null,
        })
      : new Response(null, { status: 304 });
  history.replaceState(null, "", "/pull/" + body.number);
  const pane = document.getElementById("preview-pane");
  pane.style.width = width + "px";
  const container = document.createElement("div");
  pane.replaceChildren(container);
  const mb = window.metabrowser;
  const handle = page.mountPullPage(
    container,
    { number: body.number, tab: "", reader: { initial: { etag: null, body }, fetchAfterMs: 60000 } },
    {
      createLoadingProgress: mb.createLoadingProgress,
      transitionLiveComparison: mb.transitionLiveComparison,
      errors: mb.errors,
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      ensureAsset: async () => {},
      whenIdle: mb.whenIdle,
      ensureKindAssets: async () => {},
      loadChangedFilesTree: async () => {},
      getRegisteredView: () => null,
      decorateExternalLink: mb.decorateExternalLink,
      // The link card's SDK methods, which the page calls as it draws, replaces, and puts
      // away its texts (static/plugin-sdk-views.js).
      previewLink: mb.previewLink,
      forgetPreview: mb.forgetPreview,
      disposePreviews: mb.disposePreviews,
      refChip: mb.refChip,
      refChipHtml: mb.refChipHtml,
      mergeRefs: mb.mergeRefs,
      mountRefMenus: mb.mountRefMenus,
      actorIdentity: mb.actorIdentity,
      titleNodes: mb.titleNodes,
      shortCommit: mb.shortCommit,
      countPartsNodes: mb.countPartsNodes,
      ...(${agesFrom})(document, () => ({ label: "now", className: "age" })),
      formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
      formatInteger: (value) => Number(value).toLocaleString("en-US"),
      navigation: { href: () => "/view/" },
      sourceKind: () => "filesystem",
      icons: { toggle: "" },
      mountCounterpart: mb.mountCounterpart,
    },
  );
  window.__counterpart = handle;
  await document.fonts.ready;
  const header = container.querySelector(".github-pull-header");
  const slot = header.querySelector(".view-header-end");
  for (let frame = 0; frame < 20 && !slot?.querySelector(".counterpart"); frame += 1) {
    await new Promise((resolve) => requestAnimationFrame(resolve));
  }
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const round = (value) => Math.round(value * 100) / 100;
  const box = (node) => node.getBoundingClientRect();
  const button = slot?.querySelector(":scope > .counterpart") ?? null;
  if (button === null) {
    return { button: null, slot: slot !== null, marked: slot?.hasAttribute("data-counterpart") ?? false };
  }
  // A token as the engine resolves it: a length as a probe's width, a color as its ink.
  const resolved = (property, value) => {
    const probe = document.createElement("span");
    probe.style.position = "absolute";
    probe.style[property] = value;
    container.append(probe);
    const out = property === "width" ? round(box(probe).width) : getComputedStyle(probe)[property];
    probe.remove();
    return out;
  };
  const paint = (node) => {
    const style = getComputedStyle(node);
    return { ink: style.color, fill: style.backgroundColor };
  };
  const title = header.querySelector(".github-pull-title");
  const stackSlot = header.querySelector(".github-pull-stacks");
  const group = button.querySelector(".counterpart-group");
  const open = button.querySelector('[data-web-view="open"]');
  const external = button.querySelector('[data-web-view="external"]');
  const more = button.querySelector(".counterpart-more");
  const frame = getComputedStyle(group);
  const at = box(container);
  const placed = box(group);
  const chevron = box(more);
  // A page that landed slowly holds an empty second line under a one-line title.
  header.classList.add("github-pull-title-held");
  const heldTop = round(box(group).top - at.top);
  header.classList.remove("github-pull-title-held");
  // Probe a stack button sitting directly beside View on GitHub on line 1 (mb-wzpf):
  // exact height (24 px), exact vertical alignment, 16 px icon parity, zero overlap.
  const stackMenu = page.createStackMenu(
    { number: 286, pulls: [body.number - 1, body.number, body.number + 1] },
    body.number,
    {
      link: () => document.createElement("a"),
      icon: document.createElementNS("http://www.w3.org/2000/svg", "svg"),
      currentTitle: "",
      named: false,
      titleNodes: mb.titleNodes,
      shortCommit: mb.shortCommit,
      onOpen() {},
      menus: mb.menus,
    },
  );
  const stackHiddenBefore = stackSlot?.hidden ?? null;
  stackSlot.hidden = false;
  stackSlot.replaceChildren(stackMenu.element);
  const stackTriggerEl = stackMenu.element.querySelector(".github-pull-stack-trigger");
  const stackTriggerBox = box(stackTriggerEl);
  const stackIconBox = box(stackTriggerEl.querySelector("svg"));
  const cpBoxWithStack = box(group);
  // Open the menu directly inside .github-pull-title-row to verify it stays ~4 px below line 1's
  // trigger even on wrapped 2-line titles (mb-wzpf).
  stackMenu.element.open = true;
  await new Promise((resolve) => requestAnimationFrame(resolve));
  const openMenuEl = stackMenu.element.querySelector(".github-pull-stack-menu");
  const menuGap = openMenuEl ? round(box(openMenuEl).top - stackTriggerBox.bottom) : null;
  stackMenu.element.open = false;
  const stackParity = {
    height: round(stackTriggerBox.height),
    topDelta: round(stackTriggerBox.top - cpBoxWithStack.top),
    midDelta: round(
      (stackTriggerBox.top + stackTriggerBox.height / 2) -
      (cpBoxWithStack.top + cpBoxWithStack.height / 2),
    ),
    iconWidth: round(stackIconBox.width),
    gapToCounterpart: round(cpBoxWithStack.left - stackTriggerBox.right),
    menuGap,
    paneScrolls: pane.scrollWidth > pane.clientWidth,
  };
  stackMenu.dispose();
  // Also probe two named stack buttons beside View on GitHub so narrow panes (360 px) keep a
  // readable title with zero #N overlap onto the first stack button (mb-wzpf).
  const twoMenus = [
    { number: 286, pulls: [body.number - 3, body.number - 2, body.number - 1, body.number] },
    { number: 300, pulls: [body.number - 1, body.number] },
  ].map((stack) =>
    page.createStackMenu(stack, body.number, {
      link: () => document.createElement("a"),
      icon: document.createElementNS("http://www.w3.org/2000/svg", "svg"),
      currentTitle: "",
      named: true,
      titleNodes: mb.titleNodes,
      shortCommit: mb.shortCommit,
      onOpen() {},
      menus: mb.menus,
    }),
  );
  stackSlot.replaceChildren(...twoMenus.map((m) => m.element));
  const twoStackLayout = {
    numberOverlap: round(box(title.querySelector(".github-pull-number")).right - box(stackSlot).left),
    titleTextWidth: round(box(title.querySelector(".github-pull-title-text")).width),
    gapToCounterpart: round(box(group).left - box(stackSlot).right),
    paneScrolls: pane.scrollWidth > pane.clientWidth,
  };
  for (const m of twoMenus) m.dispose();
  stackSlot.replaceChildren();
  stackSlot.hidden = true;
  return {
    heldTop,
    stackHiddenBefore,
    stackParity,
    twoStackLayout,
    button: {
      top: round(placed.top - at.top),
      end: round(at.right - placed.right),
      start: round(placed.left),
      height: round(placed.height),
      width: round(placed.width),
    },
    afterTitle:
      stackSlot !== null &&
      stackSlot.parentElement?.classList.contains("github-pull-title-actions") &&
      stackSlot.parentElement.nextElementSibling === title &&
      slot.previousElementSibling === stackSlot,
    marked: slot.hasAttribute("data-counterpart"),
    hooks: {
      root: button.hasAttribute("data-view-on-github"),
      open: open?.getAttribute("href") ?? null,
      openTarget: open?.getAttribute("target") ?? null,
      external: external?.getAttribute("href") ?? null,
      externalTarget: external?.getAttribute("target") ?? null,
      externalRel: external?.getAttribute("rel") ?? null,
    },
    label: open.getAttribute("aria-label"),
    text: open.textContent,
    markWidth: round(box(open.querySelector("svg")).width),
    textEnd: round(box(title.querySelector(".github-pull-title-text")).right),
    numberEnd: round(box(title.querySelector(".github-pull-number")).right),
    column: round(box(header).width),
    page: round(at.width),
    paneScrolls: pane.scrollWidth > pane.clientWidth,
    tokens: {
      height: resolved("width", "var(--view-header-counterpart-height)"),
      markSize: resolved("width", "var(--counterpart-icon-size)"),
      reservedWidth: resolved("width", "var(--view-header-counterpart-width)"),
    },
    states: {
      open: paint(open),
      more: paint(more),
      frame: { border: frame.borderTopColor, ground: frame.backgroundColor, radius: frame.borderTopLeftRadius },
    },
    want: {
      muted: resolved("color", "var(--muted)"),
      text: resolved("color", "var(--text)"),
      hover: resolved("backgroundColor", "var(--hover-bg)"),
      border: resolved("borderTopColor", "var(--viz-border)"),
      surface: resolved("backgroundColor", "var(--viz-surface)"),
      radius: resolved("borderTopLeftRadius", "var(--radius-pill)"),
    },
    url,
    chevron: { x: chevron.left + chevron.width / 2, y: chevron.top + chevron.height / 2 },
  };
}`;
// The chevron's ink and fill once every transition on it has ended.
const COUNTERPART_HOVERED = `(async () => {
  const more = document.querySelector("#preview-pane .github-pull-header .counterpart-more");
  await Promise.all(more.getAnimations().map((motion) => motion.finished));
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const style = getComputedStyle(more);
  return { ink: style.color, fill: style.backgroundColor, hovered: more.matches(":hover") };
})()`;
const COUNTERPART_DONE = `(() => {
  window.__counterpart?.dispose();
  window.__counterpart = null;
  delete document.documentElement.dataset.theme;
  document.documentElement.style.removeProperty("--doc-max-chars");
  return true;
})()`;

// Use the shared row builder so the layout checks follow the production markup.
const PULLS_ROWS = `async (rows, width) => {
  const { stackMemberRow, PULLS_RUN } = await import("/github/stack-member-row.js");
  const { authorLabel } = await import("/github/pull-page.js");
  const mb = window.metabrowser;
  const h = (tag, attributes = {}, children = []) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    node.append(...children);
    return node;
  };
  const nav = h("div", { class: "github-pulls" });
  nav.style.width = width + "px";
  const list = h("ul", { class: "github-pulls-list", role: "tree" });
  nav.append(list);
  document.getElementById("preview-pane").replaceChildren(nav);
  const built = rows.map((row) => {
    const heading = h("span", { class: "github-pulls-heading" });
    const identity = (login, avatar) => authorLabel(mb, login, avatar, "github-pulls-author");
    const run = stackMemberRow(heading, mb.titleNodes, identity, PULLS_RUN);
    const initial = { number: row.number, title: row.title, state: "open", place: null, author: {login: row.author, avatar: null}, readiness: null };
    run.show(initial);
    const age = h("span", { class: "github-pulls-age", "aria-hidden": "true" }, ["12mo"]);
    const toggle = h("span", { class: "github-pulls-toggle", "aria-hidden": "true" });
    const change = h("span", { class: "github-pulls-change disclosure-toggle collapsed", "aria-hidden": "true" }, [toggle]);
    const tail = h("span", { class: "github-pulls-tail" }, [run.by, age, change]);
    const anchor = h("a", { class: "github-pulls-row", href: "#", role: "treeitem", "aria-expanded": "false" }, [
      heading, tail,
      h("span", { class: "sr-only" }, [row.author + " · #" + row.number + " · 12mo"]),
    ]);
    const item = h("li", { class: "github-pulls-item", role: "none", "data-level": "2" }, [
      h("div", { class: "github-pulls-entry" }, [anchor]),
    ]);
    list.append(item);
    return { row, run, initial, item, anchor, heading, tail, age, change };
  });
  await document.fonts.ready;
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await frames();
  const bounds = (node) => node.getBoundingClientRect();
  const firstLine = (title) => title.getClientRects()[0]?.toJSON();
  const before = built.map(({ anchor, run }) => ({ height: bounds(anchor).height, title: firstLine(run.title) }));
  for (const { row, run, initial } of built) {
    run.show({ ...initial, place: row.stack, placeHint: row.stack });
  }
  await frames();
  return built.map(({ row, run, item, anchor, heading, tail, age, change }, at) => {
    const icon = bounds(heading.querySelector(".github-pull-state-icon"));
    const number = run.end.querySelector(".github-pulls-number");
    const end = bounds(number);
    const summary = bounds(tail);
    const header = bounds(heading);
    const time = bounds(age);
    const box = bounds(anchor);
    const lineHeight = parseFloat(getComputedStyle(heading).lineHeight);
    const avatar = tail.querySelector(".github-pulls-by .actor-avatar");
    const name = tail.querySelector(".github-pulls-author");
    const lines = new Map();
    for (const rect of [...run.title.getClientRects()]) {
      if (rect.width === 0) continue;
      const index = Math.floor((rect.top + rect.height / 2 - header.top) / lineHeight);
      const before = lines.get(index);
      lines.set(index, { left: Math.min(before?.left ?? rect.left, rect.left), right: Math.max(before?.right ?? rect.right, rect.right) });
    }
    const boxes = [...lines.values()];
    const textLeft = bounds(run.title.parentElement).left;
    const dateGap = parseFloat(getComputedStyle(tail).gap);
    const near = (a, b) => Math.abs(a - b) < 0.5;
    return {
      number: row.number,
      placeAccessible: run.place.classList.contains('sr-only') && run.place.getAttribute('aria-label') === row.stack,
      placeKeepsLayout: near(box.height, before[at].height) && JSON.stringify(firstLine(run.title)) === JSON.stringify(before[at].title),
      whole: number.scrollWidth <= Math.ceil(end.width) && near(end.right, header.right) && near(bounds(run.end).top, header.top),
      inside: near(summary.right, header.right) && time.right < bounds(change).left && nav.scrollWidth <= nav.clientWidth,
      titleAndAvatar: boxes.length > 0 && near(header.height, boxes.length * lineHeight) &&
        boxes.every((line, idx) =>
          line.left >= textLeft - 0.5 &&
          line.right <= (idx === 0 ? bounds(run.end).left : header.right) + 0.5,
        ) &&
        heading.contains(number) && getComputedStyle(name).visibility === "hidden" && bounds(name).width === 0 &&
        Math.abs(bounds(avatar).top + bounds(avatar).height / 2 - (summary.top + summary.height / 2)) <= 1,
      wrappedPastNumber:
        boxes.length < 2 ||
        boxes.slice(1).some((line) => line.right > bounds(run.end).left) ||
        boxes[1].right - boxes[1].left < bounds(run.end).left - textLeft,
      lastLine: near(summary.top, header.bottom) && near(bounds(avatar).left, textLeft) &&
        near(time.left, bounds(avatar).right + dateGap) && near(bounds(change).right, summary.right) &&
        near(bounds(item).height, box.height),
      iconOnFirst: near(icon.top, header.top) && near(icon.height, lineHeight),
      titleWidth: boxes.reduce((sum, line) => sum + line.right - line.left, 0),
      lines: boxes.length,
    };
  });
}`;
// A pull request's number in the shell's two surfaces that show one, Quick Search's result
// and the ref selector on a pull request's head, built as search-palette.js#appendPullResult
// and source-ref-selector.js#paint build them, over the shell's own stylesheet: their
// computed weights, and a stack's position's (mb-vrvs). The GitHub plugin's three surfaces
// are read where they are drawn, in github-pulls-stacks-chrome.mjs.
// Nav Issue rows and Issue page headers share the float wrap-around contract (`mb-892r`):
// line 1 leaves breathing room to the left of upper-right `#N` (and View on GitHub on pages),
// while wrapped lines 2+ flow across the full width below `#N`, keeping nav row 2 metadata
// untouched below the title block.
const ISSUE_WRAP = `async () => {
  const { titleHeading } = await import("/github/github-ui.js");
  const { issueStateIcon } = await import("/github/issue-state.js");
  const mb = window.metabrowser;
  const pane = document.getElementById("preview-pane");
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const r = (v) => Math.round(v * 100) / 100;
  const groupLines = (el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const rects = [...range.getClientRects()].filter((b) => b.width > 0.5 && b.height > 0.5);
    const lines = [];
    for (const b of rects) {
      const prev = lines.find((l) => Math.abs(l.top - b.top) < Math.min(l.height, b.height) * 0.5);
      if (prev) {
        prev.left = Math.min(prev.left, b.left);
        prev.right = Math.max(prev.right, b.right);
      } else {
        lines.push({ left: b.left, right: b.right, top: b.top, bottom: b.bottom, height: b.height });
      }
    }
    return lines.sort((a, b) => a.top - b.top).map((l) => ({ left: r(l.left), right: r(l.right), width: r(l.right - l.left) }));
  };
  const longTitle = "fix(header): let wrapped issue titles flow full width below the upper-right number across nav and detail views";
  const navResults = [];
  for (const width of [260, 200]) {
    const host = document.createElement("div");
    host.style.width = width + "px";
    const row = document.createElement("a");
    row.className = "github-issues-row";
    const top = document.createElement("div");
    top.className = "github-issues-row-top";
    const copy = document.createElement("span");
    copy.className = "github-issues-row-copy";
    const numEl = document.createElement("span");
    numEl.className = "github-issue-row-number";
    numEl.textContent = "#12345";
    const titleSpan = document.createElement("span");
    titleSpan.className = "github-issues-row-title";
    titleSpan.append(...mb.titleNodes(longTitle));
    copy.append(numEl, " ", titleSpan);
    top.append(issueStateIcon("open", { named: true }), copy);
    const meta = document.createElement("div");
    meta.className = "github-issues-row-meta";
    meta.textContent = "jlevy 2h ago";
    row.append(top, meta);
    host.append(row);
    pane.replaceChildren(host);
    await frames();
    const topBox = top.getBoundingClientRect();
    const numBox = numEl.getBoundingClientRect();
    const metaBox = meta.getBoundingClientRect();
    navResults.push({
      width,
      lines: groupLines(titleSpan),
      numLeft: r(numBox.left),
      numRight: r(numBox.right),
      numTop: r(numBox.top),
      topTop: r(topBox.top),
      topRight: r(topBox.right),
      topBottom: r(topBox.bottom),
      metaTop: r(metaBox.top),
    });
  }
  const pageResults = [];
  for (const width of [760, 560]) {
    pane.style.width = width + "px";
    const header = document.createElement("div");
    header.className = "github-pull-header page-header page-reading-column";
    const titleRow = document.createElement("div");
    titleRow.className = "github-pull-title-row";
    const cp = document.createElement("span");
    cp.className = "view-header-end";
    cp.setAttribute("data-counterpart", "");
    const actions = document.createElement("span");
    actions.className = "github-pull-title-actions";
    actions.append(cp);
    const { heading, titleText } = titleHeading(issueStateIcon("open", { named: false }), mb.titleNodes(longTitle), 12345);
    titleRow.append(actions, heading);
    header.append(titleRow);
    pane.replaceChildren(header);
    await frames();
    const rowBox = titleRow.getBoundingClientRect();
    const numBox = heading.querySelector(".github-pull-number").getBoundingClientRect();
    pageResults.push({
      width,
      lines: groupLines(titleText),
      numLeft: r(numBox.left),
      numRight: r(numBox.right),
      numTop: r(numBox.top),
      rowTop: r(rowBox.top),
      rowRight: r(rowBox.right),
    });
  }
  pane.style.width = "";
  return { navResults, pageResults };
}`;
const NUMBERS = `(() => {
  const h = (tag, attributes = {}, children = []) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    node.append(...children);
    return node;
  };
  const palette = h("span", { class: "search-palette-pull-number" }, ["#455"]);
  const selector = h("span", { class: "source-ref-selector-pull-number" }, ["#455"]);
  const position = h("span", { class: "github-pull-stack-position" }, ["1/6"]);
  document.getElementById("preview-pane").replaceChildren(
    h("div", { class: "search-palette-option search-palette-option-pull" }, [
      h("span", { class: "search-palette-option-text" }, [
        h("span", { class: "search-palette-description" }, [palette, " · Open"]),
      ]),
    ]),
    h("button", { class: "chip-menu-trigger source-ref-selector-toggle" }, [
      h("span", { class: "source-ref-selector-label" }, ["Pull request: ", selector]),
    ]),
    position,
  );
  const weight = (node) => getComputedStyle(node).fontWeight;
  return { palette: weight(palette), selector: weight(selector), position: weight(position) };
})()`;
const PULLS = [
  {
    number: 370,
    title: "perf: decide every region's box at first paint",
    author: "jlevy",
    stack: "2/3",
  },
  {
    number: 12345,
    title: "A five-digit pull request",
    author: "a-thirty-nine-character-github-login-x",
    stack: "3/3 · #900 1/2",
  },
  {
    number: 7,
    title: "Short",
    author: "octo",
    stack: "1/2",
  },
  // Include multiple stack positions in the row’s accessible name.
  {
    number: 4242,
    title: "Two stacks, two digits each",
    author: "octo",
    stack: "12/23 · #901 10/14",
  },
  {
    number: 4243,
    title: "Three stacks",
    author: "octo",
    stack: "3/3 · #900 1/2 · #902 4/7",
  },
];
const PULLS_WIDTHS = [420, 360, 300, 240, 180];
// The file header of a run's log: renderBadges and its RUN_STATUS_SIZERS are the view
// header's own (view-header.js), read from the served file and made here with the two
// helpers they use, and flagRunEndedBadge is app.js's own, read from the served file. The
// header is the one renderFile draws around them: the path, the badges, and the size. A
// live run ends, and a running one turns live, as app.js
// changes them in place (flagRunEndedBadge, and _mirrorActiveFromFsEntry's two lines), and
// every box of the header is read before and after.
const RUN_BADGE = `async (live, width) => {
  // Read with XMLHttpRequest: the header's measurements stand in for window.fetch.
  const served = (file) =>
    new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("GET", "/static/" + file);
      request.onload = () => resolve(request.responseText);
      request.onerror = reject;
      request.send();
    });
  const source = await served("app.js");
  const take = (start, end) => {
    const at = source.indexOf(start);
    if (at < 0) {
      throw new Error("app.js has no " + start);
    }
    return source.slice(at, source.indexOf(end, at) + end.length);
  };
  const flagRunEndedBadge = new Function(
    take("function flagRunEndedBadge(clean) {", "\\n}\\n") + "\\nreturn flagRunEndedBadge;",
  )();
  if (!window.MetabrowserViewHeader) {
    new Function(await served("view-header.js"))();
  }
  const esc = (text) => String(text).replace(/[&<>"]/g, (c) => "&#" + c.charCodeAt(0) + ";");
  const activeFiles = new Map(live ? [["logs/session.jsonl", {}]] : []);
  const notDrawnHere = () => {
    throw new Error("this header draws only its badges and a size");
  };
  const builders = window.MetabrowserViewHeader.create({
    esc,
    servedRoot: notDrawnHere,
    servedRootName: notDrawnHere,
    ownedControlAttr: notDrawnHere,
    mirrorHeading: notDrawnHere,
    getFileIcon: notDrawnHere,
    getLogicalName: notDrawnHere,
    sizeHtml: notDrawnHere,
    countHtml: notDrawnHere,
    formatAge: notDrawnHere,
    activeFiles,
  });
  const app = { ...builders, flagRunEndedBadge };
  const pane = document.getElementById("preview-pane");
  pane.style.width = width + "px";
  // A file's view header, through the view header's own builder (renderFileHeader): the
  // badges lead its metadata line.
  pane.innerHTML = app.viewHeaderHtml({
    eyebrow: "",
    iconHtml: "",
    title: "session.jsonl",
    end: "",
    line:
      app.renderBadges({ type: "jsonl", kind: "agent-log", path: "logs/session.jsonl", summary: { adapter: "claude", is_done: false } }) +
      app.viewHeaderItemsHtml(['<span class="size file-header-size">1.2 MB</span>']),
  });
  await document.fonts.ready;
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await frames();
  const header = pane.querySelector(".file-header");
  const read = () =>
    [header, ...header.querySelectorAll("*")].map((node) => {
      const r = node.getBoundingClientRect();
      return [node.className, ...[r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100)];
    });
  const before = read();
  const badge = pane.querySelector(".badge-live, .badge-running");
  const labelBefore = badge.textContent;
  if (live) {
    app.flagRunEndedBadge();
  } else {
    // _mirrorActiveFromFsEntry, as a running log turns live.
    const running = document.querySelector(".file-header-badge.badge-running");
    running.className = "file-header-badge badge-live";
    running.textContent = "Live";
  }
  await frames();
  const after = read();
  const moved = before.flatMap((box, at) =>
    JSON.stringify(box.slice(1)) === JSON.stringify(after[at].slice(1)) ? [] : [[box, after[at]]],
  );
  return { from: labelBefore, to: badge.textContent, width: Math.round(badge.getBoundingClientRect().width * 10) / 10, moved };
}`;
// The record whose status row draws an offer: to browse the checkout at the head. Code
// served on the pull request's head follows it, so no record offers a switch to it.
const OFFER_RECORDS = [["on_head", { checkoutAtHead: true }]];
// The same records by the labels the header parts give them.
const OFFERED = new Set(
  OFFER_RECORDS.map(
    ([name, change]) =>
      `${name}${Object.keys(change).length ? ` ${Object.keys(change).join(" ")}` : ""}`,
  ),
);
const TABS = ["", "files", "checks"];
const WIDTHS = [980, 760, 560, 420, 360, 320];
// Each part's header widths; together they are WIDTHS. The offers are counted in the part
// that lays out the widest pane.
const HEADER_PARTS = {
  "header-wide": [980, 760],
  "header-middle": [560, 420],
  "header-narrow": [360, 320],
};
// The label part's chips: a pale label with a description, a dark one, a very pale one
// whose border shows, white in upper case, two more of github.com's colors, one GitHub gave
// no color, and one whose color is not six hex digits; the last two are drawn neutral.
// github.com's own stylesheet computed each of the six colors in both themes
// (tests/fixtures/github-label-colors.json), and each chip is held to what it computed
// and to the formula, worked out below apart from any stylesheet.
const LABEL_CASES = [
  { name: "pale", color: "a2eeef", description: "New feature or request" },
  { name: "dark", color: "d73a4a", description: null },
  { name: "very pale", color: "f4f6f8", description: null },
  { name: "white", color: "FFFFFF", description: null },
  { name: "indigo", color: "2700af", description: null },
  { name: "gray", color: "ededed", description: null },
  { name: "no color", color: null, description: "GitHub gave it none" },
  { name: "not a color", color: "#d73a4", description: null },
];
// An hsl() color as sRGB channels, 0 to 255, its lightness clamped as CSS clamps it.
const hslChannels = (hue, saturation, lightness) => {
  const s = saturation / 100;
  const l = Math.min(100, Math.max(0, lightness)) / 100;
  const k = (n) => (n + hue / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  return [f(0), f(8), f(4)].map((value) => value * 255);
};
// GitHub's label formula (github/styles.css), as [red, green, blue, alpha] for the ground,
// the text, and the border of a label of *hex* whose properties are *hsl*, in *theme*.
const labelFormula = (hex, [hue, saturation, lightness], theme) => {
  const [r, g, b] = [0, 2, 4].map((at) => Number.parseInt(hex.slice(at, at + 2), 16));
  const perceived = (r * 0.2126 + g * 0.7152 + b * 0.0722) / 255;
  if (theme === "light") {
    return {
      background: [r, g, b, 1],
      text: perceived > 0.453 ? [0, 0, 0, 1] : [255, 255, 255, 1],
      border: [
        ...hslChannels(hue, saturation, lightness - 25),
        Math.max(0, Math.min((perceived - 0.96) * 100, 1)),
      ],
    };
  }
  const lighten = perceived < 0.6 ? (0.6 - perceived) * 100 : 0;
  const text = hslChannels(hue, saturation, lightness + lighten);
  return { background: [r, g, b, 0.18], text: [...text, 1], border: [...text, 0.3] };
};
const channels = (value) => {
  const found = /^rgba?\(([^)]+)\)$/.exec(value);
  const parts = found ? found[1].split(",").map(Number) : [];
  return parts.length === 3 ? [...parts, 1] : parts.length === 4 ? parts : null;
};
// A computed color within a unit of each channel the formula gives, and its alpha within
// the half of a hundredth Chrome rounds an alpha to.
const nearColor = (value, wanted) =>
  channels(value)?.every(
    (channel, at) => Math.abs(channel - wanted[at]) <= (at === 3 ? 0.005 : 1),
  ) ?? false;
// The selected page's actual refresh path and the shared Files/Pulls tint in a real
// engine. Classification itself has a browserless golden; this measures the paint.
const LIVE_CHANGES = `async () => {
  const realFetch = window.__realFetch ?? window.fetch;
  const fixtures = await realFetch("/fixtures.json").then((response) => response.json());
  const { mountPullPage } = await import("/github/pull-page.js");
  const mb = window.metabrowser;
  let body = structuredClone(fixtures.current.body);
  body.fresh_for_s = 1000000000;
  const pane = document.getElementById("preview-pane");
  pane.style.width = "980px";
  pane.style.height = "600px";
  pane.style.overflow = "auto";
  const container = document.createElement("main");
  pane.replaceChildren(container);
  history.replaceState(null, "", "/pull/" + body.number);
  let reads = 0;
  window.fetch = async (route) => {
    const url = new URL(route, location.href);
    if (url.pathname === "/api/plugin/github/pull") {
      reads++;
      return Response.json(body);
    }
    return new Response(null, { status: 404 });
  };
  const handle = mountPullPage(container, {
    number: body.number, tab: "",
    reader: { initial: { etag: null, body: structuredClone(body) }, fetchAfterMs: 60000 },
  }, {
    ...mb,
    ensureAsset: async () => {},
    ensureKindAssets: async () => {},
    sourceKind: () => "filesystem",
    repository: null,
    whenIdle: () => () => {},
    navigation: { href: () => "/view/" },
  });
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const until = async (test) => {
    const deadline = performance.now() + 5000;
    while (!test() && performance.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 10));
    if (!test()) throw new Error("live-change paint did not arrive");
  };
  await handle.ready;
  await document.fonts.ready;
  handle.activate();
  await frames();
  const flashes = () => [...container.querySelectorAll(".tree-item-flash-in")];
  const end = async () => {
    await Promise.allSettled(flashes().flatMap((node) => node.getAnimations()).map((animation) => animation.finished));
    await frames();
  };
  const refresh = async () => {
    const before = reads;
    window.dispatchEvent(new Event("online"));
    await until(() => reads > before);
    await frames();
  };
  const initialQuiet = flashes().length === 0;
  await refresh();
  const identicalQuiet = flashes().length === 0;
  const kept = container.querySelector(".github-pull-branches");
  const button = kept.querySelector("button");
  button?.focus({ preventScroll: true });
  const beforeBox = kept.getBoundingClientRect();
  const beforeScroll = pane.scrollTop;
  body = structuredClone(body);
  body.record_revision = "d".repeat(64);
  body.record.pull.title += " updated";
  await refresh();
  const title = container.querySelector(".github-pull-title");
  const affectedOnly = flashes().length === 1 && flashes()[0] === title;
  const retained = kept === container.querySelector(".github-pull-branches") && (!button || document.activeElement === button);
  const afterBox = kept.getBoundingClientRect();
  const stable = beforeBox.top === afterBox.top && beforeBox.height === afterBox.height && pane.scrollTop === beforeScroll;
  const animation = title.getAnimations().find((item) => item.animationName === "tree-row-flash-in");
  const ownedAnimation = animation !== undefined;
  if (animation) {
    animation.pause();
    await animation.ready;
    animation.currentTime = 0;
  }
  const atStart = animation?.currentTime === 0;
  const actual = getComputedStyle(title).backgroundColor;
  const probe = document.createElement("span");
  probe.style.backgroundColor = "var(--row-flash-bg)";
  container.append(probe);
  const wanted = getComputedStyle(probe).backgroundColor;
  probe.remove();
  // Interpolation may serialize OKLCH as OKLab. Compare physical sRGB pixels, allowing
  // one 8-bit rounding unit, while retaining the CSS strings for a failing CI log.
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  const pixel = (color) => {
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    return [...context.getImageData(0, 0, 1, 1).data];
  };
  const actualPixel = pixel(actual);
  const wantedPixel = pixel(wanted);
  const yellow = {
    actual, wanted, actualPixel, wantedPixel,
    matches: ownedAnimation && atStart && actualPixel[3] === 255 && wantedPixel[3] === 255 &&
      wantedPixel[0] > wantedPixel[2] && wantedPixel[1] > wantedPixel[2] &&
      actualPixel.every((channel, at) => Math.abs(channel - wantedPixel[at]) <= 1),
  };
  animation?.play();
  await end();
  const cleaned = flashes().length === 0;
  await refresh();
  const repeatedQuiet = flashes().length === 0;
  body.record_revision = "e".repeat(64);
  body.record.pull.title += " again";
  await refresh();
  const laterEdit = flashes().length === 1;
  handle.dispose();
  const disposed = flashes().length === 0;
  const file = document.createElement("div");
  file.className = "tree-item";
  container.append(file);
  mb.highlightChange(file);
  await frames();
  const fileMotion = getComputedStyle(file).animationName;
  mb.clearChangeHighlight(file);
  const hiddenParent = document.createElement("div");
  hiddenParent.style.display = "none";
  const hiddenFile = document.createElement("div");
  hiddenFile.className = "tree-item";
  hiddenParent.append(hiddenFile);
  container.append(hiddenParent);
  mb.highlightChange(hiddenFile);
  const hiddenConsumed = !hiddenFile.classList.contains("tree-item-flash-in");
  hiddenParent.style.display = "";
  await frames();
  const revealedQuiet = !hiddenFile.classList.contains("tree-item-flash-in") && hiddenFile.getAnimations().length === 0;
  hiddenParent.style.display = "none";
  await frames();
  hiddenParent.style.display = "";
  await frames();
  const rerevealedQuiet = !hiddenFile.classList.contains("tree-item-flash-in") && hiddenFile.getAnimations().length === 0;
  mb.highlightChange(hiddenFile);
  const revealedNewChange = hiddenFile.getAnimations().some((item) => item.animationName === "tree-row-flash-in");
  mb.clearChangeHighlight(hiddenFile);
  hiddenParent.remove();
  window.fetch = realFetch;
  return { initialQuiet, identicalQuiet, affectedOnly, retained, stable, ownedAnimation, atStart, yellow, cleaned, repeatedQuiet, laterEdit, disposed, fileMotion, hiddenConsumed, revealedQuiet, rerevealedQuiet, revealedNewChange };
}`;

const PARTS = [
  "launch",
  ...Object.keys(HEADER_PARTS),
  "offers",
  "pulls",
  "badges",
  "labels",
  "summary-wait",
  "cold-landing",
  "counterpart",
  "readiness",
  "live-changes",
  "baselines",
];
const PART = (() => {
  const at = process.argv.indexOf("--part");
  const name = at < 0 ? "all" : process.argv[at + 1];
  if (name !== "all" && !PARTS.includes(name)) {
    throw new Error(`--part takes one of ${PARTS.join(", ")}, not ${name}`);
  }
  return name;
})();
const runs = (part) => PART === "all" || PART === part;
// How long each step of the part took, on stderr, so a CI log shows where its time went.
const began = performance.now();
let lapAt = began;
const lap = (step) => {
  const now = performance.now();
  process.stderr.write(
    `${PART}: ${step} in ${Math.round(now - lapAt)} ms (${Math.round(now - began)} ms in all)\n`,
  );
  lapAt = now;
};

async function main() {
  const bin = process.env.CHROME_BIN;
  if (!bin) {
    throw new Error("CHROME_BIN names no Chrome");
  }
  if (!KPRESS || !fs.existsSync(path.join(KPRESS, "css/style-tokens.css"))) {
    throw new Error("KPRESS_STATIC holds no css/style-tokens.css");
  }
  const profiles = process.env.CHROME_PROFILES;
  if (!profiles) {
    throw new Error("CHROME_PROFILES names no directory for Chrome's profile");
  }
  const server = await serve();
  try {
    const browser = await launchChrome(bin, { profiles });
    lap("Chrome started");
    try {
      await browser.send("Page.enable");
      await browser.send("Page.navigate", { url: `http://127.0.0.1:${server.address().port}/` });
      await browser.waitFor(
        `document.readyState === "complete" && Boolean(window.metabrowser?.refChip)`,
      );
      lap("the page loaded");
      if (runs("launch")) {
        // Every face the page declares, loaded before any part lays text out in it.
        const faces = await browser.evaluate(`(async () => {
          await Promise.all([...document.fonts].map((face) => face.load().catch(() => null)));
          await document.fonts.ready;
          return [...document.fonts].map((face) => face.status);
        })()`);
        check(
          "the page, its SDK, and every face it declares load",
          faces.length > 0 && faces.every((status) => status === "loaded" || status === "error"),
          JSON.stringify(faces),
        );
        lap(`${faces.length} faces loaded`);
      }
      const offersDrawn = new Set();
      if (runs("baselines")) {
        for (const theme of ["light", "dark"]) {
          for (const width of [980, 560, 360]) {
            for (const name of ["current", "merged", "closed"]) {
              const shape = await browser.evaluate(
                `(${MEASURE})(${JSON.stringify(name)}, ${JSON.stringify({ theme })}, "checks", ${width})`,
              );
              const measured = shape.baselines;
              check(
                `${theme}, ${width} px, ${name}: chips and adjacent text share an alphabetic baseline`,
                measured !== null &&
                  measured.pairs.length > 0 &&
                  measured.pairs.every((pair) => Math.abs(pair.chip - pair.text) <= 0.25),
                JSON.stringify(measured),
              );
              if (process.env.METABROWSER_CHIP_BASELINE_MEASURE) {
                console.error(JSON.stringify({ theme, width, name, ...measured }));
              }
            }
          }
        }
      }
      const summaryWaits = [];
      const revisits = [];
      const briefs = [];
      if (runs("live-changes")) {
        const live = await browser.evaluate(`(${LIVE_CHANGES})()`);
        lap(`live-change paint ${JSON.stringify(live.yellow)}`);
        for (const [name, passed] of Object.entries(live)) {
          check(
            `live changes: ${name}`,
            name === "fileMotion"
              ? passed === "tree-row-flash-in"
              : name === "yellow"
                ? passed.matches === true
                : passed === true,
            JSON.stringify(live),
          );
        }
        await browser.send("Emulation.setEmulatedMedia", {
          features: [{ name: "prefers-reduced-motion", value: "reduce" }],
        });
        const reduced = await browser.evaluate(`(async () => {
          const node = document.createElement("div");
          document.body.append(node);
          window.metabrowser.highlightChange(node);
          const duration = getComputedStyle(node).animationDuration;
          await Promise.allSettled(node.getAnimations().map((animation) => animation.finished));
          await new Promise((resolve) => requestAnimationFrame(resolve));
          const cleared = !node.classList.contains("tree-item-flash-in");
          node.remove();
          return { duration, cleared };
        })()`);
        check(
          "live changes: reduced motion keeps the shared near-instant duration",
          reduced.duration === "0.001s" && reduced.cleared,
          JSON.stringify(reduced),
        );
        await browser.send("Emulation.setEmulatedMedia", { features: [] });
        lap("live changes and reduced motion");
      }
      const widths = PART === "all" ? WIDTHS : (HEADER_PARTS[PART] ?? []);
      for (const width of widths) {
        const seen = {};
        for (const [name, change] of RECORDS) {
          const label = `${name}${Object.keys(change).length ? ` ${Object.keys(change).join(" ")}` : ""}`;
          for (const tab of TABS) {
            // The row of ages is the same on every tab, and its stack chip arrives on each:
            // one stack, and two for the records with an avatar, the longest rows (mb-646g,
            // mb-dwha). The Diff
            // summary is the header's last row on every tab, so it is measured on each.
            const measured = {
              ...change,
              stackChip: change.avatar ? 2 : 1,
              summary: true,
            };
            const shape = await browser.evaluate(
              `(${MEASURE})(${JSON.stringify(name)}, ${JSON.stringify(measured)}, ${JSON.stringify(tab)}, ${width})`,
            );
            const where = `${width} px, ${label} ${tab || "conversation"}`;
            check(`${where}: the Diff summary is measured`, shape.summaryMoves !== null);
            if (shape.mergeShown !== null) {
              check(
                `${where}: the merge's chips and arrow show whole on their line`,
                shape.mergeShown >= 0.99,
                String(shape.mergeShown),
              );
            }
            if (shape.summaryMoves !== null) {
              const moves = shape.summaryMoves;
              check(
                `${where}: the Diff summary arriving moves nothing in the header`,
                moves.moved === null,
                JSON.stringify(moves.moved),
              );
              check(
                `${where}: the Diff summary keeps its row's height, on one line`,
                Math.abs(moves.rowBefore - moves.rowAfter) <= 0.5 &&
                  moves.toggleHeight !== null &&
                  moves.toggleHeight <= moves.rowBefore + 0.5,
                JSON.stringify(moves),
              );
              check(
                `${where}: the Diff summary starts on the header's content edge`,
                Math.abs(moves.left) <= 0.5,
                JSON.stringify(moves),
              );
              check(
                `${where}: the Diff summary's tooltip is its whole words only while cut short`,
                moves.cut
                  ? moves.tip === "2 A, 3 D, 30 M, 12 R, 12 C · +1,234 −3,423"
                  : moves.tip === null,
                JSON.stringify({ cut: moves.cut, tip: moves.tip }),
              );
              if (width === 320) {
                check(
                  `${where}: at the narrowest width the breakdown is cut short`,
                  moves.cut,
                  JSON.stringify(moves),
                );
              }
              if (moves.indent !== undefined) {
                check(
                  `${where}: the Diff summary's tree steps in from its header one level at a time`,
                  offStep(moves.indent).length === 0 &&
                    new Set(moves.indent.rows.map((row) => row.level)).size === 5,
                  JSON.stringify(moves.indent),
                );
              }
            }
            if (shape.browseLayout !== null) {
              check(
                `${where}: Browse code stays whole, inside the header, and never overlaps branch chips`,
                shape.browseLayout.text === "Browse code" &&
                  shape.browseLayout.shown >= 0.99 &&
                  !shape.browseLayout.overlaps &&
                  shape.browseLayout.rightEdge <= 0.5,
                JSON.stringify(shape.browseLayout),
              );
            }
            if (shape.chipMoves !== null) {
              const chip = shape.chipMoves;
              check(
                `${where}: a late stack button on line 1 moves nothing in Tier 2–4 metadata rows`,
                chip.metaMoved === null,
                JSON.stringify(chip.metaMoved),
              );
              // The stack button sits right of `#N` on line 1, flush before View on GitHub's slot.
              check(
                `${where}: the stack button ends flush before View on GitHub and right of #N`,
                Math.abs(chip.ends.beforeCounterpart) <= 0.5 && chip.ends.number >= -0.5,
                JSON.stringify({ ends: chip.ends }),
              );
              check(
                `${where}: a late stack button shows whole`,
                chip.chipShown >= 0.99,
                String(chip.chipShown),
              );
              // On line 1 (`.github-pull-title-row`) beside `.view-header-end`, at 24 px height & 16 px icon (`mb-wzpf`).
              check(
                `${where}: the stack button sits on line 1 beside View on GitHub at 24 px / 16 px icon`,
                chip.onTitleRow &&
                  chip.triggerHeights.every((h) => Math.abs(h - 24) <= 0.5) &&
                  chip.iconWidths.every((w) => Math.abs(w - 16) <= 0.5),
                JSON.stringify(chip),
              );
              check(
                `${where}: the stack button and title/#N do not overlap and title text stays readable`,
                chip.overlap <= 0.5 && chip.numberOverlap <= 0.5 && chip.titleTextWidth >= 20,
                JSON.stringify({
                  overlap: chip.overlap,
                  numberOverlap: chip.numberOverlap,
                  titleTextWidth: chip.titleTextWidth,
                }),
              );
              if (chip.chips === 1 || width >= 560) {
                check(
                  `${where}: a chip's position stays whole`,
                  !chip.positionCut,
                  JSON.stringify(chip),
                );
              }
              check(
                `${where}: the stack menu's heading starts on its rows' inset`,
                shape.chipMoves.headingInset !== null &&
                  Math.abs(shape.chipMoves.headingInset) <= 0.5,
                String(shape.chipMoves.headingInset),
              );
              check(
                `${where}: the stack menu's heading names the menu, once`,
                shape.chipMoves.headingNamesMenu === true,
                String(shape.chipMoves.headingNamesMenu),
              );
            }
            seen[`${label} ${tab || "conversation"}`] = { ...shape, label };
            if (shape.offers > 0) {
              offersDrawn.add(label);
            }
            // The status line is there exactly while it has something to say, here an offer,
            // each drawn where it is seen; a rate limit's hold is said in the note's place and
            // adds no line (A3, A4 of review A on #506).
            check(
              `${where}: the status line is there exactly while it draws an offer`,
              shape.statusShown === OFFERED.has(label) &&
                shape.offers === (OFFERED.has(label) ? 1 : 0),
              JSON.stringify({ statusShown: shape.statusShown, offers: shape.offers }),
            );
            const lead = shape.lead;
            if (change.lastRefresh?.outcome === "rate_limited") {
              // At every width: where it cannot be whole it is cut short, with its text as a
              // tooltip, and never leaves the line as an age does; it is said in the page's
              // own time form, a time of day today and a short date and time otherwise (B3 of
              // review B on #506). Leaving the line, the page's whole timestamp put it out of
              // view from 640 px down.
              check(
                `${where}: a rate limit's hold is said in the note's place, in the failure's ink, in view at every width`,
                lead !== null &&
                  /^GitHub rate limit reached\. Next attempt after /.test(lead.said) &&
                  !/:\d\d:\d\d/.test(lead.said) &&
                  lead.held &&
                  lead.inView &&
                  lead.textWidth >= lead.holdFloor - 0.5,
                JSON.stringify(lead),
              );
            }
            if (lead?.sentence && !lead.held) {
              // Beside the sentence the note is whole or out of view, and while it is in view
              // the login and the sentence keep their natural widths (A2 of review A on #506).
              check(
                `${where}: the note beside the sentence is whole or out of view, the login and the sentence whole while it shows`,
                !lead.inView ||
                  (!lead.cut &&
                    (lead.login === null || lead.login.width >= lead.login.natural - 0.05) &&
                    lead.action.width >= lead.action.natural - 0.05),
                JSON.stringify(lead),
              );
            }
            if (name === "current" && change.lastRefresh === undefined) {
              check(
                `${where}: a current pull request's author row has no routine receipt`,
                lead?.hidden === true && !lead.dotInView,
                JSON.stringify(lead),
              );
            }
            if (shape.readiness !== null) {
              // Tier 3 readiness slot fits its full natural badge width with no invisible sizers.
              check(
                `${where}: the readiness slot matches its natural badge width with no sizers`,
                shape.readiness.labels === 0 &&
                  Math.abs(shape.readiness.slot - shape.readiness.natural) <= 0.5,
                JSON.stringify(shape.readiness),
              );
            }
            if (shape.commentsRow !== null) {
              const isLoadingPlaceholder = name === "absent" || name === "pending";
              if (isLoadingPlaceholder) {
                check(
                  `${where}: reserved comments placeholder sits empty above change size`,
                  !shape.commentsRow.populated &&
                    shape.commentsRow.visible &&
                    shape.commentsRow.aboveSize,
                  JSON.stringify(shape.commentsRow),
                );
              } else {
                check(
                  `${where}: dedicated comments row sits above change size in primary text ink with icon and bold count`,
                  shape.commentsRow.populated &&
                    shape.commentsRow.visible &&
                    shape.commentsRow.aboveSize &&
                    shape.commentsRow.hasIcon &&
                    shape.commentsRow.linkColor === shape.commentsRow.textColor &&
                    shape.commentsRow.numWeight >= 500,
                  JSON.stringify(shape.commentsRow),
                );
              }
            }
            if (lead !== null) {
              check(
                `${where}: no dot shows beside a note of no width`,
                !lead.dotInView || (lead.inView && lead.textWidth >= 1),
                JSON.stringify(lead),
              );
              check(
                `${where}: a note cut short carries its whole text as its tooltip, and only then`,
                lead.cut ? lead.tip === lead.said : lead.tip === null,
                JSON.stringify(lead),
              );
            }
            if (shape.baselines !== null) {
              check(
                `${where}: header text and same-line chips share their alphabetic baseline`,
                shape.baselines.pairs.every((pair) => Math.abs(pair.chip - pair.text) <= 0.25),
                JSON.stringify(shape.baselines),
              );
            }
            if (shape.edges !== null) {
              const {
                iconLeft,
                textAfterIcon,
                gap,
                numberRight,
                numberLeft,
                numberOverRow,
                lineRights,
              } = shape.edges;
              check(
                `${where}: the title's icon starts on the header's left edge, its text just after it`,
                Math.abs(iconLeft) <= 0.5 && Math.abs(textAfterIcon - gap) <= 1,
                JSON.stringify(shape.edges),
              );
              check(
                `${where}: the title's number stays right of line 1 and inside the header`,
                numberRight <= 0.5 &&
                  numberOverRow !== null &&
                  numberOverRow <= 0.5 &&
                  (lineRights.length === 0 || lineRights[0] <= numberLeft + 0.5),
                JSON.stringify(shape.edges),
              );
              if (
                change.longTitle &&
                (lineRights.length >= 3 || (lineRights.length === 2 && width <= 760))
              ) {
                check(
                  `${where}: wrapped PR title line 2 extends past #N into the full header width (mb-892r)`,
                  lineRights[1] > numberLeft,
                  JSON.stringify(shape.edges),
                );
              }
            }
            // Both rows use the shared envelope: the strut and the single-line lead
            // fit inside it, so a stack chip arriving changes neither row's height.
            check(
              `${where}: the shared rows contain the stack strut and the author's single-line lead`,
              shape.strut !== null &&
                shape.strut > 0 &&
                shape.strut <= shape.agesRowHeight + 0.5 &&
                shape.metaLead !== null &&
                shape.metaLead > 0 &&
                shape.metaLead <= shape.meta + 0.5 &&
                Math.abs(shape.meta - shape.agesRowHeight) <= 0.5,
              JSON.stringify({
                agesRow: shape.agesRowHeight,
                strut: shape.strut,
                meta: shape.meta,
                lead: shape.metaLead,
              }),
            );
            check(
              `${where}: nothing ends past the header, and the pane does not scroll sideways`,
              shape.pastHeader <= 0.5 && !shape.paneScrolls,
              JSON.stringify({
                culprit: shape.culprit,
                pastHeader: shape.pastHeader,
                paneScrolls: shape.paneScrolls,
              }),
            );
            // The status line is one of the header's metadata lines (mb-2u08), there only
            // while it has something to say: a line tall, as the author's row above it is, and
            // every row one gap under the row before it. As a bordered .btn, the page's
            // Refresh made its line 26 px against the row of ages' 18, and an empty labels row
            // stood between them. The row of ages is a chip's height since the stack's slot
            // came to it (mb-646g), so the line the status line matches is the author's.
            const line = (row) => shape.lines.find((each) => each.row === row);
            const author = line("meta");
            const statusLine = line("status");
            const tall = (each) => Math.round((each.bottom - each.top) * 100) / 100;
            check(
              `${where}: the status line, when there, is as tall as the author's row, a line`,
              author !== undefined &&
                (statusLine === undefined || Math.abs(tall(statusLine) - tall(author)) <= 0.5),
              JSON.stringify(shape.lines),
            );
            // The page has no Refresh of its own (mb-ablv). Where the status line offers Retry
            // or Fetch, the remedy is its first offer, whole, inside the content edge, and no
            // taller than the line.
            check(
              `${where}: the page has no Refresh of its own`,
              shape.pageRefresh === false,
              String(shape.pageRefresh),
            );
            check(
              `${where}: the status line's remedy, where offered, is its first offer, whole, and a line tall`,
              shape.remedy === null ||
                (shape.remedy.first &&
                  shape.remedy.whole &&
                  shape.remedy.rightEdge <= 0.5 &&
                  statusLine !== undefined &&
                  Math.abs(shape.remedy.statusHeight - tall(statusLine)) <= 0.5 &&
                  shape.remedy.height <= tall(statusLine) + 0.5),
              JSON.stringify({ remedy: shape.remedy, lines: shape.lines }),
            );
            // The title keeps its larger gap. Every pair of metadata rows uses one gap.
            const gapBetween = (before) => (before.row === "title" ? shape.titleGap : shape.rowGap);
            check(
              `${where}: the title, the size line and surrounding rows keep their gaps`,
              shape.titleGap > shape.rowGap &&
                shape.lines[0]?.row === "title" &&
                shape.lines.every(
                  (each, at) =>
                    at === 0 ||
                    Math.abs(
                      each.top - shape.lines[at - 1].bottom - gapBetween(shape.lines[at - 1]),
                    ) <= 0.5,
                ),
              JSON.stringify({
                rowGap: shape.rowGap,
                titleGap: shape.titleGap,
                lines: shape.lines,
              }),
            );
            check(
              `${where}: the header follows the 5-tier hierarchy (title, meta, labels, branches, ..., size, summary)`,
              shape.lines
                .slice(0, 4)
                .map((row) => row.row)
                .join(" ") === "title meta labels branches" &&
                shape.lines.at(-2)?.row === "size" &&
                shape.lines.at(-1)?.row === "summary",
              JSON.stringify(shape.lines),
            );
            check(
              `${where}: the Diff summary keeps the shared content inset below it`,
              Math.abs(shape.bottomPadding - shape.contentPadding) <= 0.5,
              JSON.stringify([shape.bottomPadding, shape.contentPadding, shape.rowGap]),
            );
          }
        }
        lap(`the header at ${width} px`);
        // Tier 3 (`labels`) is ALWAYS present (holding at least the state badge), so both
        // labelled and unlabelled records match the cold header row-for-row unless labels
        // wrap onto a second chip line on a narrow viewport.
        const reference = seen["absent conversation"];
        const lineHeight = reference.rows.find((row) => row.row === "meta").height;
        const baseLabelsHeight = reference.rows.find((row) => row.row === "labels").height;
        for (const [key, shape] of Object.entries(seen)) {
          const offered = OFFERED.has(shape.label);
          const extraStatus = offered ? lineHeight + shape.rowGap : 0;
          const shapeLabelsHeight =
            shape.rows.find((row) => row.row === "labels")?.height ?? baseLabelsHeight;
          const labelsWrapDelta = Math.round((shapeLabelsHeight - baseLabelsHeight) * 100) / 100;
          const title = titleGivesBack(shape, reference);
          const expected = {
            header: reference.header + extraStatus + labelsWrapDelta + title.delta,
            tabBar: reference.tabBar + extraStatus + labelsWrapDelta + title.delta,
            rows: reference.rows.map((row) => {
              if (row.row === "status") {
                return { ...row, height: offered ? lineHeight : 0 };
              }
              if (row.row === "title") {
                return { ...row, height: title.title };
              }
              if (row.row === "labels") {
                return { ...row, height: shapeLabelsHeight };
              }
              return row;
            }),
          };
          check(
            `${width} px, ${key}: the header lays out to the empty record's height${title.delta < 0 ? " less its title's second line" : ""}${labelsWrapDelta > 0 ? ", with wrapped badges/labels" : ""}${extraStatus > 0 ? ", with its status line" : ""}, row by row`,
            title.ok &&
              labelsWrapDelta >= 0 &&
              Math.abs(shape.header - expected.header) <= 0.5 &&
              Math.abs(shape.tabBar - expected.tabBar) <= 0.5 &&
              JSON.stringify(shape.rows) === JSON.stringify(expected.rows),
            JSON.stringify({ expected, [key]: shape }),
          );
        }
      }
      for (const width of runs("badges") ? [980, 360] : []) {
        for (const live of [true, false]) {
          const run = await browser.evaluate(`(${RUN_BADGE})(${live}, ${width})`);
          check(
            `${width} px, a run's badge from ${run.from} to ${run.to}: nothing in the file header moves`,
            run.moved.length === 0 && run.from !== run.to,
            JSON.stringify(run),
          );
        }
      }
      if (runs("badges")) {
        lap("the run badge");
      }
      if (runs("summary-wait")) {
        for (const theme of ["light", "dark"]) {
          for (const width of [560, 420, 360]) {
            const where = `${theme}, ${width} px`;
            const drawn = await browser.evaluate(
              `(${SUMMARY_WAIT})(${width}, ${JSON.stringify(theme)}, "arrives")`,
            );
            const { waiting, arrived } = drawn;
            check(
              `${where}: while the comparison is read, the Diff summary's row holds the pending placeholder, unseen in the quiet period`,
              waiting.quiet === "hidden" &&
                waiting.shown === "visible" &&
                waiting.pulse === "tally-pending-pulse" &&
                waiting.ground === true,
              JSON.stringify(waiting),
            );
            check(
              `${where}: the placeholder is on the row's line, from the row's start, as wide as a summary of one status`,
              waiting.left !== null &&
                Math.abs(waiting.left) <= 0.5 &&
                Math.abs(waiting.centre) <= 0.5 &&
                Math.abs(waiting.width - PENDING_EM * waiting.em) <= 0.5 &&
                Math.abs(waiting.height - 0.85 * waiting.em) <= 0.5 &&
                Math.abs(waiting.row - waiting.metadataRow) <= 0.5,
              JSON.stringify(waiting),
            );
            check(
              `${where}: the summary takes the placeholder's place, and nothing in the header or under it moves`,
              !arrived.placeholder &&
                arrived.summary &&
                arrived.children === 1 &&
                Math.abs(arrived.row - waiting.row) <= 0.5 &&
                JSON.stringify(arrived.places) === JSON.stringify(waiting.places),
              JSON.stringify({ waiting, arrived }),
            );
            // The cached list's brief line in the placeholder's place (mb-z8ea): the summary's
            // words, where the summary's will be, which replaces it moving nothing.
            const briefed = await browser.evaluate(
              `(${SUMMARY_WAIT})(${width}, ${JSON.stringify(theme)}, "brief")`,
            );
            const { brief } = briefed.waiting;
            check(
              `${where}: while the comparison is read, the row holds the cached list's brief line, saying what the summary will`,
              brief !== null &&
                briefed.waiting.shown === null &&
                brief.text === briefed.arrived.text &&
                Math.abs(briefed.waiting.row - briefed.waiting.metadataRow) <= 0.5,
              JSON.stringify(briefed),
            );
            check(
              `${where}: the summary replaces the brief line with its words in the same place, and nothing in the header or under it moves`,
              brief !== null &&
                briefed.arrived.summary &&
                briefed.arrived.children === 1 &&
                Math.abs(brief.wordsLeft - briefed.arrived.wordsLeft) <= 0.5 &&
                Math.abs(brief.wordsTop - briefed.arrived.wordsTop) <= 0.5 &&
                Math.abs(brief.textRight - briefed.arrived.textRight) <= 0.5 &&
                Math.abs(briefed.arrived.row - briefed.waiting.row) <= 0.5 &&
                JSON.stringify(briefed.arrived.places) === JSON.stringify(briefed.waiting.places),
              JSON.stringify(briefed),
            );
            briefs.push({
              where,
              brief,
              summary: [
                briefed.arrived.wordsLeft,
                briefed.arrived.wordsTop,
                briefed.arrived.textRight,
              ],
              row: [briefed.waiting.row, briefed.arrived.row],
            });
            const failed = await browser.evaluate(
              `(${SUMMARY_WAIT})(${width}, ${JSON.stringify(theme)}, "fails")`,
            );
            check(
              `${where}: a read that fails leaves the row empty, at its height, and moves nothing`,
              failed.waiting.shown === "visible" &&
                !failed.arrived.placeholder &&
                !failed.arrived.summary &&
                failed.arrived.children === 0 &&
                JSON.stringify(failed.arrived.places) === JSON.stringify(failed.waiting.places),
              JSON.stringify(failed),
            );
            // The pull request whose comparison arrived, opened again in this document: its
            // summary is in the first frame that paints its record, no frame shows the
            // placeholder, and nothing is read (mb-neg9).
            const { revisit } = await browser.evaluate(
              `(${SUMMARY_WAIT})(${width}, ${JSON.stringify(theme)}, "revisit")`,
            );
            const painted = revisit.frames.at(-1);
            check(
              `${where}: opened again, the summary is drawn in the frame that paints the record, with no placeholder in any frame and no read`,
              painted?.title === true &&
                painted.summary &&
                revisit.frames.every((frame) => !frame.placeholder) &&
                revisit.reads === 0,
              JSON.stringify(revisit),
            );
            revisits.push({ where, ...revisit });
            summaryWaits.push({ where, waiting, arrived });
          }
        }
        process.stderr.write(`summary-revisit: ${JSON.stringify(revisits)}\n`);
        process.stderr.write(`summary-brief: ${JSON.stringify(briefs)}\n`);
        process.stderr.write(
          `summary-wait: ${JSON.stringify(summaryWaits.map(({ where, waiting, arrived }) => ({ where, block: [waiting.left, waiting.width, waiting.height, waiting.centre], row: [waiting.row, arrived.row], tabBar: [waiting.places.tabBar, arrived.places.tabBar], summary: [arrived.chevronLeft, arrived.wordsLeft, arrived.textRight] })))}\n`,
        );
        // The placeholder is as wide as a summary of one status, "1 M · +3 −1" to "8 M · +120
        // −30", its file count on the size line above, as each arrives in the row: it ends no
        // sooner than the shortest one's text and no later than the longest one's header,
        // from the row's start, in em of the header's type, in both themes (mb-vb51).
        const sizes = [];
        for (const theme of ["light", "dark"]) {
          const arrivals = [];
          for (const change of ONE_STATUS) {
            arrivals.push(
              await browser.evaluate(
                `(${SUMMARY_WAIT})(560, ${JSON.stringify(theme)}, "arrives", ${JSON.stringify(change)})`,
              ),
            );
          }
          const em = (value, of) => Math.round((value / of) * 100) / 100;
          const block = em(arrivals[0].waiting.width, arrivals[0].waiting.em);
          const ends = arrivals.map(({ arrived }) => ({
            label: arrived.label,
            text: em(arrived.textRight, arrived.em),
            header: em(arrived.toggleLeft + arrived.width, arrived.em),
          }));
          check(
            `${theme}: the pending placeholder is as wide as a summary of one status`,
            ends.length === ONE_STATUS.length &&
              block >= Math.min(...ends.map((end) => end.text)) &&
              block <= Math.max(...ends.map((end) => end.header)),
            JSON.stringify({ block, ends }),
          );
          const three = summaryWaits.find(({ where }) => where.startsWith(theme))?.arrived;
          check(
            `${theme}: .change-line-statuses vertical clip box encloses its glyphs without slicing overshoot or commas (mb-tky5)`,
            three?.statusesVerticalClip !== null &&
              three?.statusesVerticalClip !== undefined &&
              three.statusesVerticalClip.topClearance >= -0.5 &&
              three.statusesVerticalClip.bottomClearance >= -0.5,
            JSON.stringify(three?.statusesVerticalClip),
          );
          sizes.push({
            theme,
            block,
            ends,
            three: three ? em(three.textRight, three.em) : null,
          });
        }
        process.stderr.write(`summary-widths: ${JSON.stringify(sizes)}\n`);
        lap("the Diff summary's wait");
      }
      if (runs("cold-landing")) {
        const landings = [];
        for (const [seeded, outcomes] of [
          [false, ["quiet", "held", "slow"]],
          [true, ["quiet", "slow"]],
        ]) {
          for (const width of [560, 360]) {
            for (const labelled of [false, true]) {
              const kind = labelled ? "a labelled pull request" : "an unlabelled pull request";
              for (const outcome of outcomes) {
                const where = `${width} px, ${kind}, ${outcome}${seeded ? ", its Pulls row in hand" : ""}`;
                const run = await browser.evaluate(
                  `(${COLD_LANDING})(${width}, ${labelled}, ${JSON.stringify(outcome)}, ${seeded})`,
                );
                landings.push({ where, run });
                const { before, shownCold, landed } = run;
                check(
                  `${where}: the cold page's Diff summary row holds the placeholder from first paint, in its quiet period`,
                  before.pending === "hidden",
                  JSON.stringify(before),
                );
                check(
                  `${where}: the cold page is held unseen in the quiet period, its tab keys live`,
                  before.cold &&
                    before.header === "0" &&
                    before.column === "0" &&
                    before.live.length === 5 &&
                    before.live.every(Boolean),
                  JSON.stringify(before),
                );
                check(
                  `${where}: the cold title is ${seeded ? "the Pulls row's, the record's shape" : '"Pull request #", held at two lines'}`,
                  before.seeded === seeded &&
                    (seeded ||
                      before.title === 2 * run.inHandTitle ||
                      before.title === run.inHandTitle),
                  JSON.stringify({ before, inHandTitle: run.inHandTitle }),
                );
                // A record seen landing on a cold title held at two lines keeps them, so it
                // lands moving nothing; one that lands unseen, or under its row's title, has its
                // own lines, where it lands in hand.
                const keeps = outcome === "slow" && !seeded;
                const kept = landed.title - run.inHandTitle;
                check(
                  `${where}: the record lands where it lands in hand${keeps ? ", but for its title keeping the cold title's two lines" : ""}, the header and tab column shown together`,
                  !landed.cold &&
                    landed.header === "1" &&
                    landed.column === "1" &&
                    run.held === keeps &&
                    (keeps ? kept === 0 || kept === run.inHandTitle : kept === 0) &&
                    landed.tabBar === run.landsAt + kept &&
                    run.halfShown === 0,
                  JSON.stringify({
                    landsAt: run.landsAt,
                    inHandTitle: run.inHandTitle,
                    held: run.held,
                    landed,
                    halfShown: run.halfShown,
                  }),
                );
                if (outcome === "slow") {
                  // A read slower than the quiet period shows the cold header, rows held, its
                  // title the Pulls row's or two lines the record keeps: one with labels lands
                  // moving nothing, and one with none moves the tab bar up by the labels row
                  // and its gap (mb-2u08; review A on #608).
                  check(
                    `${where}: after the quiet period the cold header shows, rows held`,
                    shownCold.cold && shownCold.header === "1" && shownCold.column === "1",
                    JSON.stringify(shownCold),
                  );
                  check(
                    `${where}: the placeholder shows with the cold header, so its row is never seen empty`,
                    shownCold.pending === "visible",
                    JSON.stringify(shownCold),
                  );
                  // Because Tier 3 (`labels`) always holds the state badge, BOTH labelled and
                  // unlabelled pull requests land moving nothing at all!
                  check(
                    `${where}: the record lands moving nothing`,
                    shownCold.tabBar === landed.tabBar,
                    JSON.stringify({ shownCold, landed }),
                  );
                } else {
                  check(
                    `${where}: the cold header never shows, so the tab bar never moves`,
                    run.coldShown === 0 && run.tabBarsShown.length === 1,
                    JSON.stringify({ coldShown: run.coldShown, tabBarsShown: run.tabBarsShown }),
                  );
                }
                if (outcome === "held") {
                  check(
                    `${where}: a record that lands in the quiet period shows its header while the conversation still waits for its Markdown`,
                    !landed.cold && landed.header === "1" && run.bodyHeld === true,
                    JSON.stringify({ landed, bodyHeld: run.bodyHeld }),
                  );
                }
              }
            }
          }
        }
        process.stderr.write(
          `cold-landing: ${JSON.stringify(landings.map(({ where, run }) => ({ where, landsAt: run.landsAt, cold: run.shownCold.tabBar, landed: run.landed.tabBar, held: run.held, coldShown: run.coldShown })))}\n`,
        );
        lap("the cold landings");
      }
      if (runs("readiness")) {
        // On Tier 3 (unified wrapping badges & labels row), the readiness badge renders its
        // full legible pill alongside the state badge at every width from 320 px to 760 px,
        // preserving link semantics, chip height, and zero horizontal overflow.
        const sweepWidths = [320, 360, 420, 560, 760];
        const shape = await browser.evaluate(
          `(${MEASURE})("current", ${JSON.stringify({ stackChip: 1, sweep: { widths: sweepWidths, verdictWidths: [320, 420, 760] } })}, "", 760)`,
        );
        const sweep = shape.readinessSweep;
        check(
          "the readiness part measures the slot",
          sweep !== null,
          JSON.stringify(shape.readiness),
        );
        if (sweep !== null) {
          const said = new Set(sweep.widths.map((each) => each.said));
          check(
            "the link's address, name, and tooltip are consistent across widths",
            said.size === 1,
            JSON.stringify([...said]),
          );
          for (const each of sweep.widths) {
            const where = `${each.width} px (a ${each.row} px row)`;
            check(
              `${where}: the readiness badge shows in full form, matches state badge height, and fits inside the header`,
              each.fullShown &&
                each.stateHeight !== null &&
                Math.abs(each.badgeHeight - each.stateHeight) <= 0.5 &&
                each.pastRight <= 0.5,
              JSON.stringify(each),
            );
          }
          for (const each of sweep.verdicts) {
            check(
              `${each.width} px: every verdict label renders without overflowing the header`,
              each.cases > 0 && each.overflows.length === 0,
              JSON.stringify(each),
            );
          }
        }
        lap("the readiness forms measured");
      }
      // The View on GitHub button after the title's number (mb-4wqh, mb-1wly): at a pane
      // where the reading column ends short of the header's end and two where it reaches it,
      // in both themes, with a title of one line and one cut short at two. At the middle
      // width the pointer is put on the chevron, then moved away.
      if (runs("counterpart")) {
        // The server's default reading width, which the caller passes from settings.py.
        const maxChars = Number(process.env.METABROWSER_DOC_MAX_CHARS_DEFAULT);
        if (!Number.isFinite(maxChars) || maxChars <= 0) {
          throw new Error("METABROWSER_DOC_MAX_CHARS_DEFAULT names no reading width");
        }
        const tops = new Map();
        const widths = new Set();
        for (const theme of ["light", "dark"]) {
          for (const width of [980, 560, 360]) {
            for (const longTitle of [false, true]) {
              const where = `${width} px, ${theme}, a ${longTitle ? "long" : "short"} title`;
              const read = await browser.evaluate(
                `(${COUNTERPART})(${width}, ${JSON.stringify(theme)}, ${longTitle}, ${maxChars})`,
              );
              const near = (a, b) => Math.abs(a - b) <= 0.5;
              check(
                `${where}: the button is drawn after the title, in a slot marked for its room`,
                read.button !== null && read.afterTitle && read.marked,
                JSON.stringify(read),
              );
              if (read.button === null) {
                await browser.evaluate(COUNTERPART_DONE);
                continue;
              }
              const { button, tokens, states, want, hooks } = read;
              check(
                `${where}: the button links to the pull request's page on GitHub through the app's hooks`,
                read.label === "View on GitHub" &&
                  hooks.root &&
                  hooks.open === read.url &&
                  hooks.openTarget === "_blank" &&
                  hooks.external === read.url &&
                  hooks.externalTarget === "_blank" &&
                  hooks.externalRel === "noopener",
                JSON.stringify({ label: read.label, hooks, url: read.url }),
              );
              check(
                `${where}: the icon-only button sits directly beside the PR number`,
                read.text === "" &&
                  near(read.markWidth, tokens.markSize) &&
                  button.start >= read.numberEnd - 0.5,
                JSON.stringify({
                  text: read.text,
                  markWidth: read.markWidth,
                  button,
                  numberEnd: read.numberEnd,
                  tokens,
                }),
              );
              check(
                `${where}: the button is its slot's height and the width the slot holds for it`,
                near(button.height, tokens.height) && near(button.width, tokens.reservedWidth),
                JSON.stringify({ button, tokens }),
              );
              check(
                `${where}: the button stays on the title's line over a held second line`,
                near(read.heldTop, button.top),
                JSON.stringify({ heldTop: read.heldTop, top: button.top }),
              );
              check(
                `${where}: the line-1 stack button matches View on GitHub's 24 px height, 16 px icon, centerline, and ~4 px menu gap`,
                read.stackHiddenBefore === true &&
                  near(read.stackParity.height, button.height) &&
                  near(read.stackParity.topDelta, 0) &&
                  near(read.stackParity.midDelta, 0) &&
                  near(read.stackParity.iconWidth, tokens.markSize) &&
                  read.stackParity.gapToCounterpart >= 6 &&
                  read.stackParity.menuGap !== null &&
                  read.stackParity.menuGap >= 2 &&
                  read.stackParity.menuGap <= 8 &&
                  !read.stackParity.paneScrolls,
                JSON.stringify({
                  stackHiddenBefore: read.stackHiddenBefore,
                  stackParity: read.stackParity,
                  button,
                  tokens,
                }),
              );
              check(
                `${where}: two named stack buttons beside View on GitHub keep readable title text and never overlap #N`,
                read.twoStackLayout.numberOverlap <= 0.5 &&
                  read.twoStackLayout.titleTextWidth >= 20 &&
                  read.twoStackLayout.gapToCounterpart >= 6 &&
                  !read.twoStackLayout.paneScrolls,
                JSON.stringify(read.twoStackLayout),
              );
              widths.add(button.width);
              const key = `${width} ${theme}`;
              if (!tops.has(key)) {
                tops.set(key, button.top);
              }
              check(`${where}: the pane does not scroll sideways`, !read.paneScrolls);
              check(
                `${where}: link uses primary text ink and chevron is muted at rest with no fill`,
                states.open.ink === want.text &&
                  states.more.ink === want.muted &&
                  states.open.fill === "rgba(0, 0, 0, 0)" &&
                  states.more.fill === "rgba(0, 0, 0, 0)",
                JSON.stringify({ states, want }),
              );
              check(
                `${where}: the button has the joined chip group's frame`,
                states.frame.border === want.border &&
                  states.frame.ground === want.surface &&
                  states.frame.radius === want.radius,
                JSON.stringify({ frame: states.frame, want }),
              );
              if (width === 560 && !longTitle) {
                await browser.send("Input.dispatchMouseEvent", {
                  type: "mouseMoved",
                  x: read.chevron.x,
                  y: read.chevron.y,
                });
                const hovered = await browser.evaluate(COUNTERPART_HOVERED);
                check(
                  `${where}: the chevron under the pointer is in the text ink on the hover fill`,
                  hovered.hovered && hovered.ink === want.text && hovered.fill === want.hover,
                  JSON.stringify({ hovered, want }),
                );
                await browser.send("Input.dispatchMouseEvent", {
                  type: "mouseMoved",
                  x: 1,
                  y: 899,
                });
              }
              await browser.evaluate(COUNTERPART_DONE);
            }
          }
        }
        // The widths the button was drawn at, for the slot's held width (static/styles.css).
        process.stderr.write(`counterpart: the button's widths ${[...widths].join(", ")} px\n`);
        lap("the button");
      }
      if (runs("labels")) {
        const github = JSON.parse(fs.readFileSync(LABEL_COLORS, "utf8"));
        for (const theme of ["light", "dark"]) {
          const empty = await browser.evaluate(
            `(${MEASURE})("absent", ${JSON.stringify({ theme })}, "", 980)`,
          );
          const shape = await browser.evaluate(
            `(${MEASURE})("current", ${JSON.stringify({ labels: LABEL_CASES, theme })}, "", 980)`,
          );
          check(
            `${theme}: every label is drawn, in order`,
            JSON.stringify(shape.labels.map((chip) => chip.name)) ===
              JSON.stringify(LABEL_CASES.map((label) => label.name)),
            JSON.stringify(shape.labels),
          );
          const labelHeight = shape.labels[0]?.height;
          const branchHeight = shape.branchChipHeights[0];
          check(
            `${theme}: header labels and branch chips match the standard state badge height`,
            shape.branchChipHeights.length === 2 &&
              shape.branchChipHeights.every((height) => height === branchHeight) &&
              shape.labels.every((chip) => chip.height === labelHeight) &&
              labelHeight === shape.statusBadgeHeight &&
              branchHeight === shape.statusBadgeHeight,
            JSON.stringify({
              branches: shape.branchChipHeights,
              labels: shape.labels.map((chip) => chip.height),
              badge: shape.statusBadgeHeight,
            }),
          );
          check(
            `${theme}: label capitals center inside the standard badge box`,
            shape.labels.every((chip) => Math.abs(chip.capOffset) <= 0.5),
            JSON.stringify(shape.labels.map(({ name, capOffset }) => ({ name, capOffset }))),
          );
          const neutralBox = shape.labels.find((chip) => chip.name === "no color")?.box;
          for (const chip of shape.labels) {
            const label = LABEL_CASES.find((each) => each.name === chip.name);
            const where = `${theme}, the ${chip.name} label`;
            const hex = /^[0-9a-fA-F]{6}$/.test(label?.color ?? "")
              ? label.color.toLowerCase()
              : null;
            check(
              `${where}: carries GitHub's color, or none`,
              chip.color === hex,
              JSON.stringify(chip),
            );
            check(
              `${where}: its description is its tooltip, and no description no tooltip`,
              chip.tip === label?.description,
              JSON.stringify(chip),
            );
            check(
              `${where}: keeps the chip's font size, padding, border, corner, and height`,
              neutralBox !== undefined && chip.box === neutralBox,
              JSON.stringify({ chip: chip.box, neutral: neutralBox }),
            );
            if (hex === null) {
              check(
                `${where}: is the neutral chip, --muted on no ground in a --border box`,
                chip.background === "rgba(0, 0, 0, 0)" &&
                  chip.text === shape.neutral.text &&
                  chip.border === shape.neutral.border &&
                  chip.properties === null,
                JSON.stringify({ chip, neutral: shape.neutral }),
              );
              continue;
            }
            const computed = github.computed[theme][hex];
            const [r, g, b] = [0, 2, 4].map((at) => Number.parseInt(hex.slice(at, at + 2), 16));
            const [h, s, l] = computed.properties;
            check(
              `${where}: carries the properties github.com gave this color`,
              chip.properties ===
                `--github-label-r:${r};--github-label-g:${g};--github-label-b:${b};--github-label-h:${h};--github-label-s:${s};--github-label-l:${l}`,
              JSON.stringify(chip),
            );
            const formula = labelFormula(hex, computed.properties, theme);
            check(
              `${where}: its ground, text, and border are GitHub's formula's`,
              nearColor(chip.background, formula.background) &&
                nearColor(chip.text, formula.text) &&
                nearColor(chip.border, formula.border),
              JSON.stringify({ chip, formula }),
            );
            check(
              `${where}: its ground, text, and border are what github.com computed for it`,
              chip.background === computed.background &&
                chip.text === computed.color &&
                chip.border === computed.border,
              JSON.stringify({ chip, github: computed }),
            );
          }
          // A label an earlier cache names alone, without a color or a description, as a core
          // or record cached before label colors draws it, until the record that colors it
          // arrives: each chip starts and ends where the colored one does, and the rows hold.
          const bare = await browser.evaluate(
            `(${MEASURE})("current", ${JSON.stringify({
              labels: LABEL_CASES.map(({ name }) => ({ name, color: null, description: null })),
              theme,
            })}, "", 980)`,
          );
          const places = (measured) =>
            measured.labels.map((chip) => [chip.name, chip.left, chip.width]);
          check(
            `${theme}: a label's color and tooltip arriving move no chip and no row`,
            bare.labels.every((chip) => chip.color === null && chip.tip === null) &&
              JSON.stringify(places(bare)) === JSON.stringify(places(shape)) &&
              JSON.stringify(bare.rows) === JSON.stringify(shape.rows) &&
              bare.tabBar === shape.tabBar,
            JSON.stringify({
              bare: places(bare),
              colored: places(shape),
              rows: [bare.rows, shape.rows],
            }),
          );
          // The same labels named alone, with the repository's cached set in the envelope, as
          // a page first paints a record cached before label colors once the set is cached
          // (mb-varu): every chip is colored and titled as the record's own colors draw it.
          const known = await browser.evaluate(
            `(${MEASURE})("current", ${JSON.stringify({
              labels: LABEL_CASES.map(({ name }) => ({ name, color: null, description: null })),
              repositoryLabels: LABEL_CASES.filter(({ color }) =>
                /^[0-9a-fA-F]{6}$/.test(color ?? ""),
              ).map(({ name, color, description }) => ({ name, color, description })),
              theme,
            })}, "", 980)`,
          );
          // A label the set holds is drawn as its own color draws it; one it does not hold, or
          // holds without six hex digits, stays the neutral chip, with no tooltip.
          const held = new Set(
            LABEL_CASES.filter(({ color }) => /^[0-9a-fA-F]{6}$/.test(color ?? "")).map(
              ({ name }) => name,
            ),
          );
          const paint = (measured) =>
            measured.labels
              .filter((chip) => held.has(chip.name))
              .map((chip) => [
                chip.name,
                chip.color,
                chip.properties,
                chip.tip,
                chip.background,
                chip.text,
                chip.border,
              ]);
          check(
            `${theme}: a label named alone takes the repository's color and tooltip on first paint`,
            JSON.stringify(paint(known)) === JSON.stringify(paint(shape)) &&
              paint(known).length === held.size &&
              known.labels
                .filter((chip) => !held.has(chip.name))
                .every((chip) => chip.color === null && chip.tip === null),
            JSON.stringify({ known: paint(known), own: paint(shape) }),
          );
          // Tier 3 wraps cleanly when displaying 12 labels together with state and readiness
          // badges; every other row keeps its exact cold-header height.
          const title = titleGivesBack(shape, empty);
          const emptyLabelsHeight = empty.rows.find((row) => row.row === "labels").height;
          const shapeLabelsHeight = shape.rows.find((row) => row.row === "labels").height;
          const labelsWrapDelta = Math.round((shapeLabelsHeight - emptyLabelsHeight) * 100) / 100;
          check(
            `${theme}: a header with labels of every color keeps every other row at its empty height${title.delta < 0 ? " less its title's second line" : ""}`,
            title.ok &&
              labelsWrapDelta >= 0 &&
              Math.abs(shape.header - (empty.header + title.delta + labelsWrapDelta)) <= 0.5 &&
              Math.abs(shape.tabBar - (empty.tabBar + title.delta + labelsWrapDelta)) <= 0.5 &&
              JSON.stringify(shape.rows) ===
                JSON.stringify(
                  empty.rows.map((row) =>
                    row.row === "title"
                      ? { ...row, height: title.title }
                      : row.row === "labels"
                        ? { ...row, height: shapeLabelsHeight }
                        : row,
                  ),
                ),
            JSON.stringify({ empty: empty.rows, labels: shape.rows, title, labelsWrapDelta }),
          );
        }
        lap("the labels in both themes");
      }
      if (runs("pulls")) {
        const numbers = await browser.evaluate(NUMBERS);
        check(
          "a pull request's number is bold in Quick Search and the ref selector, as a stack's position is",
          numbers.palette === "700" && numbers.selector === "700" && numbers.position === "700",
          JSON.stringify(numbers),
        );
        const issueWrap = await browser.evaluate(`(${ISSUE_WRAP})()`);
        for (const row of issueWrap.navResults) {
          check(
            `${row.width} px, nav Issue row: line 1 leaves room for upper-right #N, line 2 extends past #N, and metadata stays below (mb-892r)`,
            row.lines.length >= 2 &&
              row.lines[0].right <= row.numLeft + 0.5 &&
              row.lines[1].right > row.numLeft &&
              Math.abs(row.numRight - row.topRight) <= 0.5 &&
              Math.abs(row.numTop - row.topTop) <= 0.5 &&
              row.metaTop >= row.topBottom - 0.5,
            JSON.stringify(row),
          );
        }
        for (const page of issueWrap.pageResults) {
          check(
            `${page.width} px, Issue page header: line 1 leaves room for upper-right #N and line 2 extends past #N into full header width (mb-892r)`,
            page.lines.length >= 2 &&
              page.lines[0].right <= page.numLeft + 0.5 &&
              page.lines[1].right > page.numLeft &&
              Math.abs(page.numTop - page.rowTop) <= 1,
            JSON.stringify(page),
          );
        }
      }
      for (const width of runs("pulls") ? PULLS_WIDTHS : []) {
        const rows = await browser.evaluate(`(${PULLS_ROWS})(${JSON.stringify(PULLS)}, ${width})`);
        for (const row of rows) {
          const where = `${width} px, Pulls row #${row.number}`;
          check(
            `${where}: a late stack place stays accessible and leaves the layout stable`,
            row.placeAccessible && row.placeKeepsLayout,
            JSON.stringify(row),
          );
          check(
            where +
              ": the title wraps beside the state icon, flows full width under #N, and the summary holds the age and number",
            row.titleAndAvatar &&
              row.wrappedPastNumber &&
              row.lastLine &&
              row.iconOnFirst &&
              row.whole &&
              row.inside &&
              row.titleWidth >= 20,
            JSON.stringify(row),
          );
        }
        if (process.env.METABROWSER_PULLS_HEADER_MEASURE) {
          console.error(JSON.stringify({ width, rows }));
        }
        lap(`the Pulls rows at ${width} px`);
      }
      // The records that carry an offer, mounted for the offers alone; in the header parts
      // they are measured with every other record.
      if (runs("offers")) {
        for (const [name, change] of OFFER_RECORDS) {
          const shape = await browser.evaluate(
            `(${MEASURE})(${JSON.stringify(name)}, ${JSON.stringify(change)}, "", 980)`,
          );
          if (shape.offers > 0) {
            offersDrawn.add(
              `${name}${Object.keys(change).length ? ` ${Object.keys(change).join(" ")}` : ""}`,
            );
          }
        }
        check(
          "the offer is drawn by the record that carries it",
          offersDrawn.has("on_head checkoutAtHead"),
          JSON.stringify([...offersDrawn]),
        );
        lap("the offers");
      }
    } finally {
      await browser.close();
    }
    lap("Chrome closed");
  } finally {
    server.close();
  }
}

main()
  .catch((error) => {
    failures.push(`pull header session threw: ${error?.stack || error}`);
  })
  .then(() => {
    if (failures.length > 0) {
      console.error(failures.join("\n"));
      process.exitCode = 1;
    } else {
      console.log(`pull header in Chrome, ${PART}: ${checks} checks passed`);
    }
  });
