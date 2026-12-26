// Headless Chrome verification of the unified Companion Rail contract and content-independent
// vertical spacing across Pull Requests, Issues, Documents, and Folder Overview (mb-wkd4).
//
// Serves production stylesheets (`static/styles.css`, `github/styles.css`, `folder/overview.css`,
// `folder/pulse.css`, `markdown/markdown.css`) and `builtin_plugins/github/metadata-rail.js`
// directly to Chrome so real CSS container queries, CSS Grid, and `--reading-unit` math run.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const SRC = path.join(root, "src/metabrowser");
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
const near = (a, b, tol = 1.5) =>
  typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= tol;

const DOC_MAX_CHARS = Number(process.env.DOC_MAX_CHARS);
if (!Number.isFinite(DOC_MAX_CHARS) || DOC_MAX_CHARS <= 0) {
  throw new Error("DOC_MAX_CHARS must be a positive integer");
}

const PAGE = `<!doctype html><html style="--doc-max-chars: ${DOC_MAX_CHARS}"><head><meta charset="utf-8"><title>companion rails</title>
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/builtin_plugins/github/styles.css">
<link rel="stylesheet" href="/builtin_plugins/folder/file_type_summary.css">
<link rel="stylesheet" href="/builtin_plugins/folder/overview.css">
<link rel="stylesheet" href="/builtin_plugins/folder/pulse.css">
<link rel="stylesheet" href="/builtin_plugins/markdown/markdown.css">
<style>html, body { margin: 0; height: 100%; }</style>
</head><body>
<div id="app" class="container" style="height: 100vh;">
  <div id="preview-frame" class="preview-frame">
    <div id="preview-pane" class="preview-pane"></div>
  </div>
</div>
</body></html>`;

const TYPES = { ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript" };
function serve() {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    if (url.pathname === "/") {
      response.writeHead(200, { "content-type": "text/html" });
      response.end(PAGE);
      return;
    }
    const rel = url.pathname.replace(/^\/+/, "");
    const file = path.resolve(SRC, rel);
    if (!file.startsWith(SRC + path.sep) || !fs.existsSync(file)) {
      response.writeHead(404);
      response.end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "text/plain" });
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

const RUN = `async () => {
  const { renderMetadataRail } = await import("/builtin_plugins/github/metadata-rail.js");
  const mb = {
    formatInteger: (n) => String(n),
    titleNodes: (text) => [document.createTextNode(text)],
    icons: {
      svg: () => '<svg viewBox="0 0 16 16" width="14" height="14"></svg>',
      withClass: (_n, cls) => '<svg class="' + cls + '" viewBox="0 0 16 16" width="14" height="14"></svg>',
    },
    actorIdentity: (login) => {
      const span = document.createElement("span");
      span.className = "actor-identity";
      const av = document.createElement("span");
      av.className = "actor-avatar";
      const nm = document.createElement("span");
      nm.className = "actor-name";
      nm.textContent = login;
      span.append(av, nm);
      return span;
    },
    ageLabel: () => {
      const s = document.createElement("span");
      s.textContent = "1d";
      return s;
    },
  };
  const waitFrames = () =>
    new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const app = document.getElementById("app");
  const pane = document.getElementById("preview-pane");
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);

  const buildPrPage = (cardCount) => {
    const host = document.createElement("div");
    host.className = "content-body github-pull-host github-pull";
    host.setAttribute("data-active-view", "true");
    const sticky = document.createElement("div");
    sticky.className = "github-sticky-slot";
    sticky.innerHTML =
      '<div class="github-sticky-header" hidden><span class="github-sticky-icon">●</span><span class="github-sticky-title">Sample pull request</span><span class="github-sticky-number">#1</span><span class="github-sticky-subtitle">Open · 1 comment</span></div>';
    const header = document.createElement("div");
    header.className = "github-pull-header page-header page-reading-column";
    header.innerHTML = '<h1 class="page-heading">Sample pull request</h1>';
    const tabCol = document.createElement("div");
    tabCol.className = "page-reading-column";
    tabCol.innerHTML =
      '<div class="tab-bar" role="tablist"><button class="tab-btn active">Conversation</button><button class="tab-btn">Changes</button></div>';
    const body = document.createElement("div");
    body.className = "github-pull-body github-detail-main page-reading-column";
    for (let i = 0; i < cardCount; i++) {
      const card = document.createElement("section");
      card.className = "page-card github-pull-card github-pull-event";
      card.innerHTML =
        '<div class="github-pull-card-head">alice commented</div><div class="github-pull-text chrome-prose"><p>Line ' +
        i +
        "</p></div>";
      body.append(card);
    }
    const railSlot = document.createElement("div");
    railSlot.className = "github-rail-slot page-reading-column";
    const rail = renderMetadataRail(
      {
        kind: "pull",
        reviewers: [
          { login: "very-long-reviewer-login-thirtyninechar", state: "CHANGES_REQUESTED" },
        ],
        assignees: [{ login: "alice" }],
        projects: [{ title: "Companion Rail Harmonization Roadmap Tracking Project" }],
        milestone: {
          title: "Q4 2026 Companion Rail Milestone Release",
          open_issues: 1,
          closed_issues: 4,
        },
        development: [
          {
            number: 42,
            title: "Fix test_companion_rails_and_vertical_rhythm_share_one_contract failure",
            state: "open",
          },
        ],
        participants: [{ login: "alice" }, { login: "bob" }],
      },
      { mb },
    );
    railSlot.append(rail);
    const layout = document.createElement("div");
    layout.className = "github-detail-layout";
    layout.append(body, railSlot);
    host.append(header, tabCol, sticky, layout);
    return { host, header, tabCol, body, railSlot, rail };
  };

  // 1. Tall viewport (1440x1200) short vs. long PR vertical spacing invariance + wide rail geometry
  const shortPr = buildPrPage(1);
  pane.replaceChildren(shortPr.host);
  await waitFrames();
  const measurePr = (p) => {
    const paneRect = pane.getBoundingClientRect();
    const headerRect = p.header.getBoundingClientRect();
    const tabRect = p.tabCol.getBoundingClientRect();
    const bodyRect = p.body.getBoundingClientRect();
    const firstCardRect = p.body.firstElementChild.getBoundingClientRect();
    const railSlotRect = p.railSlot.getBoundingClientRect();
    const heading = p.rail.querySelector(".github-rail-sections .companion-rail-heading");
    const section = p.rail.querySelector(".github-rail-section");
    const disclosure = p.rail.querySelector(".github-rail-narrow-disclosure");
    const sectionsBox = p.rail.querySelector(".github-rail-sections");
    const hs = getComputedStyle(heading);
    const ss = getComputedStyle(section);
    const ds = getComputedStyle(disclosure);
    const contentPadX = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--content-padding-x"));
    return {
      paneWidth: pane.clientWidth,
      paneRight: paneRect.right,
      paneOverflowPx: pane.scrollWidth - pane.clientWidth,
      contentPadX,
      headerToTabGap: tabRect.top - headerRect.bottom,
      tabToBodyGap: bodyRect.top - tabRect.bottom,
      bodyTop: bodyRect.top,
      firstCardLeft: firstCardRect.left,
      firstCardRight: firstCardRect.right,
      firstCardTop: firstCardRect.top,
      railLeft: railSlotRect.left,
      railRight: railSlotRect.right,
      railTop: railSlotRect.top,
      railBottom: railSlotRect.bottom,
      railWidth: railSlotRect.width,
      headingTop: heading.getBoundingClientRect().top,
      headingTransform: hs.textTransform,
      headingWeight: hs.fontWeight,
      sectionBorderBottom: parseFloat(ss.borderBottomWidth),
      disclosureDisplay: ds.display,
      disclosureBg: ds.backgroundColor,
      disclosureBorder: parseFloat(ds.borderTopWidth),
      sectionsDisplay: getComputedStyle(sectionsBox).display,
    };
  };
  const wideShort = measurePr(shortPr);

  const longPr = buildPrPage(24);
  pane.replaceChildren(longPr.host);
  await waitFrames();
  const wideLong = measurePr(longPr);

  // 2. Nav collapsed centering (--reading-unit includes companion-rail-span)
  pane.replaceChildren(shortPr.host);
  app.setAttribute("data-nav-collapsed", "");
  await waitFrames();
  const centered = measurePr(shortPr);
  const paneContentRight = pane.getBoundingClientRect().left + pane.clientWidth;
  const leftMargin = centered.firstCardLeft - pane.getBoundingClientRect().left;
  const rightMargin = paneContentRight - centered.railRight;
  const headerAlignLeft =
    shortPr.header.querySelector(".page-heading").getBoundingClientRect().left -
    centered.firstCardLeft;
  // Real scroll test for sticky bar pinning + symmetric collapsed-nav alignment (B3)
  pane.replaceChildren(longPr.host);
  const longStickyEl = longPr.host.querySelector(".github-sticky-header");
  longStickyEl.hidden = false;
  pane.scrollTop = 600;
  await waitFrames();
  const paneRectScrolled = pane.getBoundingClientRect();
  const longCardRect = longPr.body.firstElementChild.getBoundingClientRect();
  const longRailRect = longPr.railSlot.getBoundingClientRect();
  const longStickyRect = longStickyEl.getBoundingClientRect();
  const stickyPinned = {
    topDelta: longStickyRect.top - paneRectScrolled.top,
    iconLeftDelta:
      longStickyEl.querySelector(".github-sticky-icon").getBoundingClientRect().left -
      longCardRect.left,
    subtitleRightDelta:
      longStickyEl.querySelector(".github-sticky-subtitle").getBoundingClientRect().right -
      longRailRect.right,
  };
  pane.scrollTop = 0;
  longStickyEl.hidden = true;

  // Stack page (.github-pull.github-pull-stack-page with direct .github-pull > .github-pull-body, B2)
  const stackHost = document.createElement("div");
  stackHost.className = "content-body github-pull-host github-pull github-pull-stack-page";
  stackHost.setAttribute("data-active-view", "true");
  const stackHeader = document.createElement("div");
  stackHeader.className = "github-pull-header page-header page-reading-column";
  stackHeader.innerHTML = '<h1 class="page-heading">Sample stack</h1>';
  const stackBody = document.createElement("div");
  stackBody.className = "github-pull-body page-reading-column";
  stackBody.innerHTML = '<section class="page-card github-pull-card">Layer 1</section>';
  stackHost.append(stackHeader, stackBody);
  pane.replaceChildren(stackHost);
  await waitFrames();
  const stackHeaderLeft = stackHeader.querySelector(".page-heading").getBoundingClientRect().left;
  const stackCardLeft = stackBody.firstElementChild.getBoundingClientRect().left;
  const stackCentered = {
    headerVsCardLeft: stackHeaderLeft - stackCardLeft,
    leftMargin: stackCardLeft - pane.getBoundingClientRect().left,
  };

  // 2b. Issue page (.github-issue-page with .github-detail-shell > .github-detail-layout)
  const issueHost = document.createElement("div");
  issueHost.className = "content-body github-pull-host github-pull github-issue-page";
  issueHost.setAttribute("data-active-view", "true");
  const issueSticky = document.createElement("div");
  issueSticky.className = "github-sticky-slot";
  const issueHeader = document.createElement("div");
  issueHeader.className = "github-pull-header page-header page-reading-column";
  issueHeader.innerHTML = '<h1 class="page-heading">Sample issue</h1>';
  const issueBody = document.createElement("div");
  issueBody.className = "github-pull-body github-detail-main page-reading-column";
  issueBody.innerHTML =
    '<section class="page-card github-pull-card"><div class="github-pull-card-head">alice opened</div><div class="github-pull-text chrome-prose"><p>Short body</p></div></section>';
  const issueRailSlot = document.createElement("div");
  issueRailSlot.className = "github-rail-slot page-reading-column";
  const issueRail = renderMetadataRail(
    {
      kind: "issue",
      assignees: [{ login: "alice" }],
      milestone: { title: "v2.0", open_issues: 2, closed_issues: 3 },
      participants: [{ login: "alice" }],
    },
    { mb },
  );
  issueRailSlot.append(issueRail);
  const issueLayout = document.createElement("div");
  issueLayout.className = "github-detail-layout";
  issueLayout.append(issueBody, issueRailSlot);
  const issueShell = document.createElement("div");
  issueShell.className = "github-detail-shell";
  issueShell.append(issueLayout);
  issueHost.append(issueSticky, issueHeader, issueShell);
  pane.replaceChildren(issueHost);
  await waitFrames();
  const issueCardRect = issueBody.firstElementChild.getBoundingClientRect();
  const issueRailRect = issueRailSlot.getBoundingClientRect();
  const issueHeaderRect = issueHeader.getBoundingClientRect();
  const issueBodyRect = issueBody.getBoundingClientRect();
  const issuePaneContentRight = pane.getBoundingClientRect().left + pane.clientWidth;
  const issueCentered = {
    headerToBodyGap: issueBodyRect.top - issueHeaderRect.bottom,
    railGap: issueRailRect.left - issueCardRect.right,
    railWidth: issueRailRect.width,
    leftMargin: issueCardRect.left - pane.getBoundingClientRect().left,
    rightMargin: issuePaneContentRight - issueRailRect.right,
  };
  app.removeAttribute("data-nav-collapsed");
  pane.replaceChildren(shortPr.host);

  // 3. Narrow pane (< 70rem): 900px disclosure placement + 320px/420px overflow truncation (A2)
  pane.style.flex = "0 0 900px";
  pane.style.width = "900px";
  pane.style.maxWidth = "900px";
  await waitFrames();
  const narrowClosed = measurePr(shortPr);
  const disclosure = shortPr.rail.querySelector(".github-rail-narrow-disclosure");
  disclosure.open = true;
  await waitFrames();
  const narrowOpen = measurePr(shortPr);
  disclosure.open = false;

  pane.style.flex = "0 0 320px";
  pane.style.width = "320px";
  pane.style.maxWidth = "320px";
  await waitFrames();
  const summaryEl320 = shortPr.rail.querySelector(".github-rail-narrow-summary");
  const narrow320Closed = {
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    summaryRight: summaryEl320.getBoundingClientRect().right,
    paneContentRight: pane.getBoundingClientRect().left + pane.clientWidth,
  };
  disclosure.open = true;
  await waitFrames();
  const narrow320 = {
    ...narrow320Closed,
    expandedOverflowPx: pane.scrollWidth - pane.clientWidth,
  };
  disclosure.open = false;
  pane.style.flex = "";
  pane.style.width = "";
  pane.style.maxWidth = "";

  // 3b. Wide 72rem PR with wide --doc-max-chars (140) and long milestone/project titles (A4, A5)
  document.documentElement.style.setProperty("--doc-max-chars", "140");
  pane.style.flex = "0 0 72rem";
  pane.style.width = "72rem";
  pane.style.maxWidth = "72rem";
  await waitFrames();
  const pr72HeaderRect = shortPr.header.getBoundingClientRect();
  const pr72CardRect = shortPr.body.firstElementChild.getBoundingClientRect();
  const pr72TabRect = shortPr.tabCol.getBoundingClientRect();
  const pr72RailSlot = shortPr.railSlot;
  const pr72ProjectTitle = shortPr.rail.querySelector(".github-rail-item-title");
  const pr72ReviewerActor = shortPr.rail.querySelector(".github-rail-row > .actor-identity");
  const prWide140 = {
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    headerContentRight:
      pr72HeaderRect.right - parseFloat(getComputedStyle(shortPr.header).paddingRight),
    tabBarRight: pr72TabRect.right,
    cardRight: pr72CardRect.right,
    railLeft: pr72RailSlot.getBoundingClientRect().left,
    railOverflowPx: pr72RailSlot.scrollWidth - pr72RailSlot.clientWidth,
    reviewerActorOverflowPx: pr72ReviewerActor.scrollWidth - pr72ReviewerActor.clientWidth,
    projectTitleWhiteSpace: getComputedStyle(pr72ProjectTitle).whiteSpace,
  };
  document.documentElement.style.setProperty("--doc-max-chars", String(${DOC_MAX_CHARS}));
  pane.style.flex = "";
  pane.style.width = "";
  pane.style.maxWidth = "";

  // 4. Wide-band Document TOC has zero fade-in animation (animationName === "none")
  const docHost = document.createElement("div");
  docHost.className = "content-body metabrowser-kpress-host metabrowser-markdown-document";
  docHost.setAttribute("data-active-view", "true");
  docHost.innerHTML =
    '<article class="kpress kpress-doc"><div class="kpress-doc-layout"><nav class="kpress-toc"><div class="kpress-toc-title">Contents</div></nav><div class="kpress-prose kpress-long-text"><p>Body</p></div></div></article>';
  pane.replaceChildren(docHost);
  await waitFrames();
  const tocAnimationName = getComputedStyle(docHost.querySelector(".kpress-toc")).animationName;

  // 5. Overview at 72rem with wide --doc-max-chars (105): zero horizontal overflow and in-flow
  // File Overview legend expanding vertically so it never collides with README below.
  document.documentElement.style.setProperty("--doc-max-chars", "105");
  pane.style.flex = "0 0 72rem";
  pane.style.width = "72rem";
  pane.style.maxWidth = "72rem";
  const ovHost = document.createElement("div");
  ovHost.className = "content-body folder-overview-host";
  ovHost.setAttribute("data-active-view", "true");
  const legendItems = Array.from({ length: 14 }, (_, i) =>
    '<div class="file-type-summary-legend-item" style="height:22px">Type ' + i + "</div>",
  ).join("");
  ovHost.innerHTML =
    '<div class="folder-overview-stack">' +
    '<section class="folder-overview-panel folder-overview-panel-surface">' +
    '<div class="folder-overview-panel-body repo-pulse-body">' +
    '<div class="repo-pulse-main" style="height:80px">Pulse</div>' +
    '<aside class="repo-pulse-rail"><div class="repo-pulse-rail-group">About</div></aside>' +
    "</div></section>" +
    '<section class="folder-overview-panel folder-overview-panel-surface">' +
    '<div class="folder-overview-panel-body file-overview-body">' +
    '<div style="height:24px">Controls</div>' +
    '<div style="height:40px">Totals</div>' +
    '<div class="file-overview-breakdown"><div class="file-type-summary"><div class="file-type-summary-body">' +
    '<div class="file-type-summary-share"><div class="file-type-summary-legend">' + legendItems + "</div></div>" +
    '<div class="file-type-summary-details" style="height:24px">Details</div>' +
    "</div></div></div>" +
    "<div></div>" +
    "</div></section>" +
    '<section class="folder-overview-panel folder-overview-panel-document" id="readme-panel">' +
    '<div class="folder-overview-panel-body"><div style="height:80px">README</div></div>' +
    "</section></div>";
  pane.replaceChildren(ovHost);
  await waitFrames();
  const pulseRailRect = ovHost.querySelector(".repo-pulse-rail").getBoundingClientRect();
  const legendShareRect = ovHost.querySelector(".file-type-summary-share").getBoundingClientRect();
  const readmePanelRect = ovHost.querySelector("#readme-panel").getBoundingClientRect();
  const overview72 = {
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    pulseRailLeft: pulseRailRect.left,
    legendRailLeft: legendShareRect.left,
    legendBottom: legendShareRect.bottom,
    readmeTop: readmePanelRect.top,
  };

  // 5b. Wide Overview with [hidden] legend (state === "zero-bytes", Review A1): Details keeps
  // full body width and zero dead implicit row-gap void above the next block.
  const zeroHost = document.createElement("div");
  zeroHost.className = "content-body folder-overview-host";
  zeroHost.setAttribute("data-active-view", "true");
  zeroHost.innerHTML =
    '<div class="folder-overview-stack">' +
    '<section class="folder-overview-panel folder-overview-panel-surface">' +
    '<div class="folder-overview-panel-body file-overview-body">' +
    '<div class="file-overview-breakdown"><div class="file-type-summary"><div class="file-type-summary-body">' +
    '<div class="file-type-summary-share"><div class="file-type-summary-legend" hidden></div></div>' +
    '<div class="file-type-summary-details" style="height:24px">Details</div>' +
    "</div></div></div>" +
    '<div id="after-summary" style="height:24px">After</div>' +
    "</div></section></div>";
  pane.replaceChildren(zeroHost);
  await waitFrames();
  const zeroBodyRect = zeroHost.querySelector(".file-overview-body").getBoundingClientRect();
  const zeroDetailsRect = zeroHost.querySelector(".file-type-summary-details").getBoundingClientRect();
  const zeroAfterRect = zeroHost.querySelector("#after-summary").getBoundingClientRect();
  const overviewHiddenLegend = {
    bodyWidth: zeroBodyRect.width,
    detailsWidth: zeroDetailsRect.width,
    detailsToAfterGap: zeroAfterRect.top - zeroDetailsRect.bottom,
  };

  document.documentElement.style.setProperty("--doc-max-chars", String(${DOC_MAX_CHARS}));
  pane.style.flex = "";
  pane.style.width = "";
  pane.style.maxWidth = "";

  return {
    rem,
    wideShort,
    wideLong,
    centered: { leftMargin, rightMargin, headerAlignLeft },
    stickyPinned,
    stackCentered,
    issueCentered,
    narrowClosed,
    narrowOpen,
    narrow320,
    prWide140,
    tocAnimationName,
    overview72,
    overviewHiddenLegend,
  };
}`;

const server = await serve();
const { port } = /** @type {import("node:net").AddressInfo} */ (server.address());
/** @type {Awaited<ReturnType<typeof launchChrome>> | null} */
let chrome = null;
try {
  chrome = await launchChrome(/** @type {string} */ (process.env.CHROME_BIN), {
    profiles: /** @type {string} */ (process.env.CHROME_PROFILES),
    width: 1440,
    height: 1200,
  });
  await chrome.send("Page.enable");
  await chrome.send("Page.navigate", { url: `http://127.0.0.1:${port}/` });
  await chrome.waitFor("document.readyState === 'complete'");
  const m = await chrome.evaluate(`(${RUN})()`);

  // 1. Short vs. long PR vertical spacing invariance at tall 1440x1200 viewport (mb-idnf)
  check(
    "short PR header-to-tab vertical gap matches long PR (no viewport row stretch)",
    near(m.wideShort.headerToTabGap, m.wideLong.headerToTabGap, 0.5) &&
      m.wideShort.headerToTabGap <= 2,
    JSON.stringify({ short: m.wideShort.headerToTabGap, long: m.wideLong.headerToTabGap }),
  );
  check(
    "short PR tab-to-body vertical gap matches long PR (no viewport row stretch)",
    near(m.wideShort.tabToBodyGap, m.wideLong.tabToBodyGap, 0.5) && m.wideShort.tabToBodyGap <= 2,
    JSON.stringify({ short: m.wideShort.tabToBodyGap, long: m.wideLong.tabToBodyGap }),
  );

  // 2. Wide-pane (>= 70rem) companion rail geometry & visual vocabulary (mb-qx61)
  check(
    "wide PR rail sits 3rem right of the reading card (never stranded at far viewport edge)",
    near(m.wideShort.railLeft - m.wideShort.firstCardRight, 3 * m.rem, 1.5),
    JSON.stringify({
      gap: m.wideShort.railLeft - m.wideShort.firstCardRight,
      expected: 3 * m.rem,
    }),
  );
  check(
    "wide PR rail is 15rem wide and stays inside pane right gutter without overflow",
    near(m.wideShort.railWidth, 15 * m.rem, 1.5) &&
      m.wideShort.railRight <= m.wideShort.paneRight - m.wideShort.contentPadX + 1.5 &&
      m.wideShort.paneOverflowPx <= 0,
    JSON.stringify(m.wideShort),
  );
  check(
    "wide PR rail starts flush with body top (top-aligned with first card)",
    near(m.wideShort.railTop, m.wideShort.bodyTop, 1.0) &&
      near(m.wideShort.headingTop, m.wideShort.firstCardTop, 2.0),
    JSON.stringify({
      railTop: m.wideShort.railTop,
      bodyTop: m.wideShort.bodyTop,
      headingTop: m.wideShort.headingTop,
      firstCardTop: m.wideShort.firstCardTop,
    }),
  );
  check(
    "wide PR rail headings use uppercase bold label grammar and zero inter-section bottom rules",
    m.wideShort.headingTransform === "uppercase" &&
      Number(m.wideShort.headingWeight) >= 700 &&
      m.wideShort.sectionBorderBottom === 0 &&
      m.wideShort.disclosureDisplay === "none",
    JSON.stringify(m.wideShort),
  );
  check(
    "collapsed-nav wide PR centers reading column + companion rail symmetrically via --reading-unit",
    near(m.centered.leftMargin, m.centered.rightMargin, 1.0) &&
      m.centered.leftMargin > 40 &&
      near(m.centered.headerAlignLeft, 0, 1.0),
    JSON.stringify(m.centered),
  );
  check(
    "scrolled collapsed-nav PR pins sticky header at top of pane aligned symmetrically between cardLeft and railRight (B3)",
    near(m.stickyPinned.topDelta, 0, 1.0) &&
      near(m.stickyPinned.iconLeftDelta, 0, 1.0) &&
      near(m.stickyPinned.subtitleRightDelta, 0, 1.5),
    JSON.stringify(m.stickyPinned),
  );
  check(
    "collapsed-nav Stack page aligns direct .github-pull > .github-pull-body with its centered header (B2)",
    near(m.stackCentered.headerVsCardLeft, 0, 1.0) && m.stackCentered.leftMargin > 40,
    JSON.stringify(m.stackCentered),
  );
  check(
    "wide Issue page shares identical companion rail geometry, zero vertical stretch, and --reading-unit centering",
    m.issueCentered.headerToBodyGap <= 2 &&
      near(m.issueCentered.railGap, 3 * m.rem, 1.5) &&
      near(m.issueCentered.railWidth, 15 * m.rem, 1.5) &&
      near(m.issueCentered.leftMargin, m.issueCentered.rightMargin, 1.0) &&
      m.issueCentered.leftMargin > 40,
    JSON.stringify(m.issueCentered),
  );

  // 3. Narrow-pane (< 70rem) borderless top disclosure & wrapping grid (mb-ax4a)
  check(
    "narrow PR rail sits ABOVE the body (not buried at the bottom) and aligns on left edge",
    m.narrowClosed.railBottom <= m.narrowClosed.bodyTop + 1.0 &&
      near(m.narrowClosed.railLeft, m.narrowClosed.firstCardLeft - m.narrowClosed.contentPadX, 1.5),
    JSON.stringify(m.narrowClosed),
  );
  check(
    "narrow PR disclosure is borderless on transparent ground and expands as a multi-column grid",
    m.narrowClosed.disclosureBorder === 0 &&
      m.narrowClosed.disclosureBg === "rgba(0, 0, 0, 0)" &&
      m.narrowClosed.sectionsDisplay === "none" &&
      m.narrowOpen.sectionsDisplay === "grid",
    JSON.stringify({ closed: m.narrowClosed, open: m.narrowOpen }),
  );
  check(
    "narrow 320px PR disclosure (closed and expanded) truncates/wraps long bits, identifiers, and logins with zero horizontal pane overflow (A2, B4)",
    m.narrow320.paneOverflowPx <= 0 &&
      m.narrow320.expandedOverflowPx <= 0 &&
      m.narrow320.summaryRight <= m.narrow320.paneContentRight + 1.0,
    JSON.stringify(m.narrow320),
  );
  check(
    "wide 72rem PR at 140 chars caps header and tab bar to cardRight and contains long milestone/project/entity/reviewer items inside rail (A4, A5, B4)",
    m.prWide140.paneOverflowPx <= 0 &&
      m.prWide140.headerContentRight <= m.prWide140.cardRight + 1.0 &&
      m.prWide140.tabBarRight <= m.prWide140.cardRight + 1.0 &&
      near(m.prWide140.railLeft - m.prWide140.cardRight, 3 * m.rem, 1.5) &&
      m.prWide140.railOverflowPx <= 1 &&
      m.prWide140.reviewerActorOverflowPx <= 1 &&
      m.prWide140.projectTitleWhiteSpace === "nowrap",
    JSON.stringify(m.prWide140),
  );

  // 4. Wide Document TOC has no fade-in animation (mb-a631)
  check(
    "wide docked Document TOC paints without a fade-in animation",
    m.tocAnimationName === "none",
    m.tocAnimationName,
  );

  // 5. Overview at 72rem with wide --doc-max-chars (mb-a631)
  check(
    "Overview at 72rem with 105-char measure keeps zero overflow, aligned rail lefts, and no legend/README overlap",
    m.overview72.paneOverflowPx <= 0 &&
      near(m.overview72.pulseRailLeft, m.overview72.legendRailLeft, 1.0) &&
      m.overview72.legendBottom <= m.overview72.readmeTop + 1.0,
    JSON.stringify(m.overview72),
  );
  check(
    "wide Overview with [hidden] legend keeps full Details width and zero dead vertical row-gap void (A1)",
    near(m.overviewHiddenLegend.detailsWidth, m.overviewHiddenLegend.bodyWidth, 1.5) &&
      m.overviewHiddenLegend.detailsToAfterGap <= 20,
    JSON.stringify(m.overviewHiddenLegend),
  );
} finally {
  await chrome?.close();
  server.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`companion rails in Chrome: ${checks} checks passed\n`);
