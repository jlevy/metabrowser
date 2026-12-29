// The `/pulls` wide-row page (`builtin_plugins/github/pulls-page.js`), laid out by headless
// Chrome in both light and dark themes: the production page module, `static/object-list.js`,
// `static/view-header.js`, the shell's SDK, and stylesheets, mounted on recorded answers.
//
//   CHROME_BIN=/path/to/chrome KPRESS_STATIC=/dir/with/css/and/fonts \
//     CHROME_PROFILES=/dir/the/caller/removes node tests/dom/github-pulls-page-chrome.mjs
//
// Verifies in both themes:
// - SDK view-header frame mounts with "Pull Requests", non-duplicative empty `.view-header-line`
//   on the unfiltered view, `.tab-bar.view-header-tabs`, three `.tab-btn` filter tabs carrying the
//   canonical Open/Closed/All counts, and counterpart corner slot;
// - Wide rows render with zero horizontal overflow, branch merge notation (`head → base`),
//   and real `<img class="actor-avatar-image">` avatars passing the strict `avatarUrl` allowlist;
// - Arriving `changes` and `readiness` facets from the real `rowLines`/`rowReadiness` ->
//   `publishPullFacets` lanes paint into their reserved trailing slots with valid readiness tone,
//   zero layout shift on row height/title/meta, and preserved avatar `<img>` DOM identity;
// - Clicking and pressing Enter on a PR row navigate cleanly through real `navigation.js` ->
//   `MetabrowserMainTabs.openRoute("/pull/...")` with zero unhandled rejections;
// - Clicking the `Closed` filter tab switches the list in place.

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const STATIC = path.join(root, "src/metabrowser/static");
const GITHUB = path.join(root, "src/metabrowser/builtin_plugins/github");
const KPRESS = process.env.KPRESS_STATIC ? path.resolve(process.env.KPRESS_STATIC) : null;
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
const TOLERANCE_PX = 0.5;
const near = (a, b, tolerance = TOLERANCE_PX) =>
  typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= tolerance;

const fixture = (name) =>
  JSON.parse(fs.readFileSync(path.join(root, "tests/fixtures", name), "utf8"));
const recorded = fixture("github-pulls-readiness-responses.json");
const rowsOf = (answer) => answer.body.rows.map((row) => JSON.parse(row));
const summed = fixture("github-pull-files-summary-responses.json").summed.body;
const AVATAR_URL = "https://avatars.githubusercontent.com/u/1?s=40";
const AVATAR_SVG_B64 = Buffer.from(
  '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"><circle cx="9" cy="9" r="9" fill="#4f46e5"/></svg>',
  "utf8",
).toString("base64");
const listRows = rowsOf(recorded.list).map((row) => ({
  ...row,
  actor: row.actor ? { ...row.actor, avatar_url: AVATAR_URL } : null,
}));
const closedRows = rowsOf(recorded.more)
  .filter((row) => row.state === "closed" || row.state === "merged")
  .map((row) => ({
    ...row,
    actor: row.actor ? { ...row.actor, avatar_url: AVATAR_URL } : null,
  }));

const openSlice = listRows.slice(0, 8);
const ANSWERS = {
  open: {
    ...recorded.list.body,
    list: "open",
    total: openSlice.length,
    fetched: openSlice.length,
    next_after: null,
    rows: openSlice,
  },
  closed: {
    ...recorded.list.body,
    list: "closed",
    total: closedRows.length,
    fetched: closedRows.length,
    next_after: null,
    rows: closedRows,
  },
  statuses: {
    ...recorded.scanned.body,
    rows: [...rowsOf(recorded.scanned), ...rowsOf(recorded.scanned_more)],
  },
  lines: { source: summed.source, row: summed.rows.find((row) => row.number === 106) },
};

const SDK = [
  "icons.js",
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "filter-controls.js",
  "menus.js",
  "asset-loader.js",
  "view-header.js",
  "plugin-sdk.js",
  "plugin-sdk-views.js",
];

const PAGE = `<!doctype html><html><head><meta charset="utf-8"><title>pulls-page</title>
<meta http-equiv="Content-Security-Policy" content="img-src 'self' data: https://avatars.githubusercontent.com">
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/github/styles.css">
<script>
  window.METABROWSER_SETTINGS = { SYNTAX_HIGHLIGHT_MAX_BYTES: 524288, SYNTAX_LANGUAGE_BY_BASENAME: {}, SYNTAX_LANGUAGE_BY_EXTENSION: {} };
  window.METABROWSER_REPOSITORY_CONTEXT = { host: "github.com", owner: "octo", name: "demo" };
  window.METABROWSER_ASSET_BUNDLES = {
    "object-list": [{ module: "/static/object-list.js" }],
    "view-header": [{ src: "/static/view-header.js", provides: "MetabrowserViewHeader" }],
  };
</script>
${SDK.map((name) => `<script src="/static/${name}"></script>`).join("\n")}
</head><body style="margin:0"><main id="preview-pane" style="width:920px;height:700px;overflow:auto"></main></body></html>`;

const TYPES = {
  ".css": "text/css",
  ".js": "text/javascript",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};

function serve() {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    let file = null;
    if (url.pathname === "/") {
      response.writeHead(200, { "content-type": "text/html" });
      response.end(PAGE);
      return;
    }
    if (url.pathname === "/answers.json") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify(ANSWERS));
      return;
    }
    if (url.pathname.startsWith("/static/")) {
      file = path.join(STATIC, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/github/")) {
      file = path.join(GITHUB, url.pathname.slice(8));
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

const RUN_THEME = `async (theme) => {
  window.__page?.dispose();
  (await import("/github/row-readiness.js")).documentReadiness.clear();
  (await import("/github/row-lines.js")).documentRowLines.clear();
  document.documentElement.dataset.theme = theme;
  const answers = window.__answers ??= await (await fetch("/answers.json")).json();
  const pageMod = window.__pageMod ??= await import("/github/pulls-page.js");
  const heldFacets = [];
  window.__releaseFacets = () => heldFacets.splice(0).forEach((fn) => fn());
  const respond = (body, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  const statuses = new Map(answers.statuses.rows.map((row) => [row.number, row]));
  window.__fetches = [];
  window.fetch = async (route) => {
    const url = new URL(route, location.href);
    window.__fetches.push(url.pathname + url.search);
    if (url.pathname === "/api/counterpart") {
      return respond({ url: "https://github.com/octo/demo/pulls", label: "View on GitHub" });
    }
    if (url.pathname === "/api/plugin/github/labels") {
      return respond({ labels: [] });
    }
    if (url.pathname === "/api/plugin/github/pulls") {
      const state = url.searchParams.get("state") ?? "open";
      return respond(state === "closed" ? answers.closed : answers.open);
    }
    if (url.pathname === "/api/plugin/github/pulls-refresh") {
      return respond({ refresh: "not_due", pulls: answers.open, status_scan: "not_due", status_scan_at: null });
    }
    if (url.pathname === "/api/plugin/github/pull-statuses") {
      const numbers = (url.searchParams.get("numbers") ?? "").split(",").map(Number);
      await new Promise((resolve) => heldFacets.push(resolve));
      return respond({
        ...answers.statuses,
        rows: numbers.map((n) => statuses.get(n)).filter(Boolean),
      });
    }
    if (url.pathname === "/api/plugin/github/pull-files-summary") {
      const numbers = (url.searchParams.get("numbers") ?? "").split(",").map(Number);
      await new Promise((resolve) => heldFacets.push(resolve));
      return respond({
        source: answers.lines.source,
        rows: numbers.map((n) => ({ ...answers.lines.row, number: n })),
      });
    }
    return respond({ rows: [] });
  };

  const consoleErrors = [];
  const unhandledRejections = [];
  const onRejection = (event) => {
    unhandledRejections.push(String(event.reason));
  };
  window.addEventListener("unhandledrejection", onRejection);
  const origErr = console.error;
  console.error = (...args) => {
    consoleErrors.push(args.map((a) => (a instanceof Error ? a.stack || a.message : String(a))).join(" "));
    origErr(...args);
  };
  const openedRoutes = [];
  window.MetabrowserMainTabs = {
    openRoute(href) {
      openedRoutes.push(href);
      return true;
    },
  };
  const pane = document.getElementById("preview-pane");
  pane.replaceChildren();
  window.__page = pageMod.mountPullsPage(pane, {}, window.metabrowser);

  const waitFor = async (predicate, label, limitMs = 5000) => {
    const start = performance.now();
    while (!predicate()) {
      if (performance.now() - start > limitMs) {
        throw new Error(
          "timed out waiting for " +
            label +
            " | items=" +
            pane.querySelectorAll(".mb-object-item").length +
            " | listHtml=" +
            (pane.querySelector(".github-pulls-page-list")?.innerHTML ?? "NONE").slice(0, 260) +
            " | obj106=" +
            Boolean(window.metabrowser.objects.get({ type: "pull-request", id: "106" })) +
            " | fetches=" +
            JSON.stringify(window.__fetches) +
            " | errors=" +
            JSON.stringify(consoleErrors),
        );
      }
      await new Promise((r) => requestAnimationFrame(r));
    }
  };

  await waitFor(
    () =>
      pane.querySelectorAll(".mb-object-item").length >= 4 &&
      pane.querySelector(".view-header-title") !== null &&
      pane.querySelector('.mb-object-item[data-object-id="106"] img.actor-avatar-image') !== null &&
      heldFacets.length >= 2,
    "/pulls initial render, avatar img, and real facet lane requests",
  );
  // Wait for the CDP-intercepted avatar <img> to finish decoding before snapshotting layout.
  await waitFor(() => {
    const img = pane.querySelector('.mb-object-item[data-object-id="106"] img.actor-avatar-image');
    return img !== null && img.complete && img.naturalWidth > 0;
  }, "avatar img decode");
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

  const firstItem = pane.querySelector('.mb-object-item[data-object-id="106"]') ?? pane.querySelector(".mb-object-item");
  const firstId = firstItem.dataset.objectId;
  const actorBefore = firstItem.querySelector(".actor-identity");
  const avatarImgBefore = firstItem.querySelector("img.actor-avatar-image");
  const headerLineEl = pane.querySelector(".view-header-line");
  const summaryNumbers = [...(headerLineEl?.querySelectorAll(".summary-number") ?? [])].map((el) => ({
    text: el.textContent,
    weight: Number.parseInt(getComputedStyle(el).fontWeight, 10),
  }));
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height };
  };
  const before = {
    row: box(firstItem),
    title: box(firstItem.querySelector(".mb-object-slot-title")),
    meta: box(firstItem.querySelector(".mb-object-slot-meta")),
    changes: box(firstItem.querySelector(".github-pull-wide-changes")),
    readiness: box(firstItem.querySelector(".github-pull-wide-readiness")),
    overflowX: pane.scrollWidth - pane.clientWidth,
    headerTitle: pane.querySelector(".view-header-title")?.textContent ?? "",
    headerLineText: headerLineEl?.innerText?.trim() ?? "",
    summaryNumbers,
    tabLabels: [...pane.querySelectorAll(".view-header-tabs .tab-btn")].map((b) => b.dataset.pullsFilter),
    tabCounts: [...pane.querySelectorAll(".view-header-tabs .tab-btn")].map((b) => ({
      filter: b.dataset.pullsFilter,
      count: b.querySelector(".github-pulls-filter-count")?.textContent?.trim() ?? "",
    })),
    hasMergeRefs: firstItem.querySelector(".merge-refs") !== null,
    hasAvatarImg: avatarImgBefore instanceof HTMLImageElement && avatarImgBefore.naturalWidth > 0,
    bg: getComputedStyle(pane.querySelector(".github-pulls-page")).backgroundColor,
    ink: getComputedStyle(firstItem.querySelector(".mb-object-row")).color,
  };

  // Release ONLY the real pageRowLines and pageRowReadiness fetches — no manual objects.put (A12).
  window.__releaseFacets();
  await waitFor(
    () =>
      (firstItem.querySelector(".github-pull-wide-changes")?.textContent ?? "").includes("+") &&
      firstItem.querySelector(".github-pull-readiness-icon") !== null,
    "real facet lane arrival",
  );
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

  const actorAfter = firstItem.querySelector(".actor-identity");
  const avatarImgAfter = firstItem.querySelector("img.actor-avatar-image");
  const readinessEl = firstItem.querySelector(".github-pull-readiness-icon");
  const after = {
    row: box(firstItem),
    title: box(firstItem.querySelector(".mb-object-slot-title")),
    meta: box(firstItem.querySelector(".mb-object-slot-meta")),
    changes: box(firstItem.querySelector(".github-pull-wide-changes")),
    readiness: box(readinessEl),
    changesText: firstItem.querySelector(".github-pull-wide-changes")?.textContent ?? "",
    readinessVerdict: readinessEl?.dataset?.verdict ?? null,
    readinessTone: readinessEl?.dataset?.tone ?? null,
    actorNodePreserved: actorBefore !== null && actorBefore === actorAfter,
    avatarImgPreserved:
      avatarImgBefore instanceof HTMLImageElement &&
      avatarImgBefore === avatarImgAfter &&
      avatarImgAfter.complete &&
      avatarImgAfter.naturalWidth > 0,
    overflowX: pane.scrollWidth - pane.clientWidth,
  };

  // Activate row via click and Enter through real navigation.js -> openRoute (A1).
  const firstLink = firstItem.querySelector("a.mb-object-row");
  firstLink.click();
  firstLink.focus();
  firstLink.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  await new Promise((r) => setTimeout(r, 20));

  // Click the Closed filter tab and confirm rows switch in place.
  const closedBtn = pane.querySelector('.view-header-tabs .tab-btn[data-pulls-filter="closed"]');
  closedBtn.click();
  await waitFor(() => {
    const ids = [...pane.querySelectorAll(".mb-object-item")].map((el) => el.dataset.objectId);
    return ids.length > 0 && !ids.includes("106");
  }, "Closed filter switch");
  const closedIds = [...pane.querySelectorAll(".mb-object-item")].map((el) => el.dataset.objectId);
  const closedActive = closedBtn.classList.contains("active");

  window.removeEventListener("unhandledrejection", onRejection);
  console.error = origErr;
  return {
    before,
    after,
    openedRoutes,
    firstId,
    closedIds,
    closedActive,
    consoleErrors,
    unhandledRejections,
  };
}`;

// The status bar and the advisory under a failed, truncated list, at a reading inset the
// test sets (/pulls sets no reading unit, so its own inset is 0px and could not tell a rule
// that drops the inset from one that keeps it): each starts where the view header's row
// does, at its icon, the pane's content gutter plus the inset.
const READING_INSET_PX = 48;
const RUN_ALIGN = `async (inset) => {
  window.__page?.dispose();
  const answers = window.__answers;
  const failed = {
    ...answers.open,
    truncated: true,
    // Non-ambient Tier 2 failure so the inline status bar renders over the cached list for alignment checks.
    last_refresh: { outcome: "gh_failed", message: null, reset_at: null, at: answers.open.fetched_at },
  };
  const respond = (body) =>
    new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  window.fetch = async (route) => {
    const url = new URL(route, location.href);
    if (url.pathname === "/api/counterpart") {
      return respond({ url: "https://github.com/octo/demo/pulls", label: "View on GitHub" });
    }
    if (url.pathname === "/api/plugin/github/pulls") {
      return respond(failed);
    }
    return respond({ rows: [] });
  };
  const pane = document.getElementById("preview-pane");
  pane.replaceChildren();
  window.__page = window.__pageMod.mountPullsPage(pane, {}, window.metabrowser);
  pane.querySelector(".github-pulls-page").style.setProperty("--reading-inset", inset + "px");
  const start = performance.now();
  const shownEl = (selector) => {
    const el = pane.querySelector(selector);
    return el !== null && !el.hidden && el.getBoundingClientRect().width > 0 ? el : null;
  };
  while (!(shownEl(".github-pulls-page-status") && shownEl(".github-pulls-advisory") && shownEl(".view-header-icon"))) {
    if (performance.now() - start > 5000) {
      throw new Error("timed out waiting for the status bar and advisory");
    }
    await new Promise((r) => requestAnimationFrame(r));
  }
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const status = shownEl(".github-pulls-page-status");
  const range = document.createRange();
  range.selectNodeContents(status);
  const statusText = [...range.getClientRects()].filter((r) => r.width > 0);
  const gutter = Number.parseFloat(getComputedStyle(pane).getPropertyValue("--content-padding-x"));
  return {
    gutter: pane.getBoundingClientRect().left + gutter + inset,
    header: shownEl(".view-header-icon").getBoundingClientRect().left,
    status: Math.min(...statusText.map((r) => r.left)),
    advisory: shownEl(".github-pulls-advisory").getBoundingClientRect().left,
  };
}`;

const bin = process.env.CHROME_BIN;
const profiles = process.env.CHROME_PROFILES;
if (!bin || !profiles) {
  throw new Error("CHROME_BIN and CHROME_PROFILES are required");
}
const server = await serve();
const { port } = /** @type {import("node:net").AddressInfo} */ (server.address());
const browser = await launchChrome(bin, { profiles });
try {
  await browser.send("Runtime.enable");
  await browser.send("Page.enable");
  // Fulfill strict `avatars.githubusercontent.com` `<img>` requests locally without network access (A12).
  await browser.send("Fetch.enable", {
    patterns: [{ urlPattern: "https://avatars.githubusercontent.com/*" }],
  });
  browser.on("Fetch.requestPaused", (params) => {
    void browser.send("Fetch.fulfillRequest", {
      requestId: params.requestId,
      responseCode: 200,
      responseHeaders: [
        { name: "content-type", value: "image/svg+xml" },
        { name: "access-control-allow-origin", value: "*" },
      ],
      body: AVATAR_SVG_B64,
    });
  });
  await browser.send("Page.navigate", { url: `http://127.0.0.1:${port}/` });
  await browser.waitFor(
    `document.readyState === "complete" && Boolean(window.metabrowser?.objects) && Boolean(window.MetabrowserViewHeader?.mountFrame)`,
  );
  await browser.evaluate(
    `Promise.all([...document.fonts].map((face) => face.load().catch(() => null))).then(() => document.fonts.ready).then(() => true)`,
  );

  const themes = {};
  for (const theme of ["light", "dark"]) {
    const result = await browser.evaluate(`(${RUN_THEME})(${JSON.stringify(theme)})`);
    themes[theme] = result;
    check(`${theme}: header title is Pull requests`, result.before.headerTitle === "Pull requests");
    check(
      `${theme}: unfiltered header line omits duplicate tab counts and tabs carry exact counts`,
      result.before.headerLineText === "" &&
        result.before.summaryNumbers.length === 0 &&
        JSON.stringify(result.before.tabCounts) ===
          JSON.stringify([
            { filter: "open", count: "100" },
            { filter: "closed", count: "2" },
            { filter: "all", count: "102" },
          ]),
      `line=${JSON.stringify(result.before.headerLineText)} tabs=${JSON.stringify(result.before.tabCounts)}`,
    );
    check(
      `${theme}: header filter tabs are open, closed, all`,
      JSON.stringify(result.before.tabLabels) === JSON.stringify(["open", "closed", "all"]),
      JSON.stringify(result.before.tabLabels),
    );
    check(`${theme}: wide row draws mergeRefs branches`, result.before.hasMergeRefs);
    check(`${theme}: wide row loads real avatar <img> element`, result.before.hasAvatarImg);
    check(
      `${theme}: zero horizontal overflow before facets`,
      result.before.overflowX <= 1,
      `overflow=${result.before.overflowX}`,
    );
    check(
      `${theme}: zero horizontal overflow after facets`,
      result.after.overflowX <= 1,
      `overflow=${result.after.overflowX}`,
    );
    check(
      `${theme}: row height unchanged when changes + readiness facets arrive`,
      near(result.before.row.height, result.after.row.height),
      `${result.before.row.height} -> ${result.after.row.height}`,
    );
    check(
      `${theme}: title position unchanged when facets arrive`,
      near(result.before.title.top, result.after.title.top) &&
        near(result.before.title.left, result.after.title.left),
      `before=${JSON.stringify(result.before.title)} after=${JSON.stringify(result.after.title)}`,
    );
    check(
      `${theme}: meta position unchanged when facets arrive`,
      near(result.before.meta.top, result.after.meta.top) &&
        near(result.before.meta.left, result.after.meta.left),
      `before=${JSON.stringify(result.before.meta)} after=${JSON.stringify(result.after.meta)}`,
    );
    check(
      `${theme}: actor identity DOM node preserved across live facet arrival`,
      result.after.actorNodePreserved,
    );
    check(
      `${theme}: real avatar <img> DOM node preserved across live facet arrival`,
      result.after.avatarImgPreserved,
    );
    check(
      `${theme}: changes facet text rendered from real rowLines lane`,
      result.after.changesText.includes("+1,093"),
      result.after.changesText,
    );
    check(
      `${theme}: readiness facet icon rendered with valid tone from real rowReadiness lane`,
      result.after.readinessVerdict === "ready" && result.after.readinessTone === "success",
      `verdict=${result.after.readinessVerdict} tone=${result.after.readinessTone}`,
    );
    check(
      `${theme}: row click and Enter route through real navigation.js openRoute with zero errors`,
      JSON.stringify(result.openedRoutes) ===
        JSON.stringify([`/pull/${result.firstId}`, `/pull/${result.firstId}`]) &&
        result.consoleErrors.length === 0 &&
        result.unhandledRejections.length === 0,
      `opened=${JSON.stringify(result.openedRoutes)} errs=${JSON.stringify(result.consoleErrors)} rej=${JSON.stringify(result.unhandledRejections)}`,
    );
    check(
      `${theme}: Closed tab switches displayed rows`,
      result.closedActive && result.closedIds.length > 0 && !result.closedIds.includes("106"),
      JSON.stringify(result.closedIds),
    );
  }

  const aligned = await browser.evaluate(`(${RUN_ALIGN})(${READING_INSET_PX})`);
  check(
    "status bar and advisory start with the view header, at the content gutter plus the reading inset",
    near(aligned.header, aligned.gutter) &&
      near(aligned.status, aligned.gutter) &&
      near(aligned.advisory, aligned.gutter),
    JSON.stringify(aligned),
  );
  check(
    "light and dark themes resolve distinct token backgrounds and inks",
    themes.light.before.bg !== themes.dark.before.bg &&
      themes.light.before.ink !== themes.dark.before.ink,
    `${themes.light.before.bg} vs ${themes.dark.before.bg}`,
  );
} finally {
  await browser.close();
  server.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`pulls page in Chrome: ${checks} checks passed\n`);
