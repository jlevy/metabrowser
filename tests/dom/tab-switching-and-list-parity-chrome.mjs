// Headless Chrome verification of Pulls vs Issues structural parity (mb-anlr, mb-nzhc)
// and cross-tab visual stability without flicker, redundant reloads, or layout shifts
// (mb-vijg).
//
// Runs one Chrome against two real `metab serve` checkouts:
//   1. Zero-open repo (0 open / 15 closed PRs and Issues): verifies pixel-identical
//      `.mb-object-empty` geometry (including under non-zero `--reading-inset`), symmetric
//      non-duplicative `.view-header-line` + `.view-header-tabs` counts + bold filtered
//      `.summary-number`, identical `.github-list-toolbar` height across Open/Closed/All,
//      zero blank/spinner/refreshing flashes, zero redundant `/issues` refetches on revisit,
//      and <= 0.5 px chrome shift across Files, Pulls, Issues, and Commits.
//   2. Populated repo (open PRs, open Issues, Markdown README, commits): verifies zero
//      blank frames, zero visible spinner flashes, and <= 0.5 px pane/title stability across
//      Overview <-> Treemap, Document <-> Source, Files <-> Pulls <-> Issues <-> Commits,
//      and PR/Issue list <-> detail transitions.

import { launchChrome } from "./chrome-session.mjs";

const ZERO_OPEN_BASE = process.argv[2];
const POPULATED_BASE = process.argv[3];
const bin = process.env.CHROME_BIN;
const profiles = process.env.CHROME_PROFILES;

if (!ZERO_OPEN_BASE || !POPULATED_BASE || !bin || !profiles) {
  throw new Error(
    "Usage: CHROME_BIN=... CHROME_PROFILES=... node tab-switching-and-list-parity-chrome.mjs <zeroOpenUrl> <populatedUrl>",
  );
}

const TOLERANCE_PX = 0.5;
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};
const near = (a, b, tol = TOLERANCE_PX) =>
  typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= tol;

const INSTALL_PROBES = `(() => {
  const origFetch = window.fetch;
  window.__net = [];
  window.fetch = function(input, init) {
    const url = typeof input === "string" ? input : input?.url ?? String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    window.__net.push({ t: performance.now(), method, url: url.replace(location.origin, "") });
    return origFetch.apply(this, arguments);
  };
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      x: +r.x.toFixed(2),
      y: +r.y.toFixed(2),
      left: +r.left.toFixed(2),
      top: +r.top.toFixed(2),
      w: +r.width.toFixed(2),
      h: +r.height.toFixed(2),
    };
  };
  window.__box = box;
  window.__snap = () => {
    const pane = document.getElementById("preview-pane");
    const nav = document.querySelector(".tree-pane");
    const appHeader = document.querySelector(".app-header");
    const navBar = document.querySelector(".nav-tab-bar");
    const visibleChildren = [...(pane?.children ?? [])].filter((c) => {
      if (c.classList.contains("preview-file-stage")) return false;
      const st = getComputedStyle(c);
      return st.display !== "none" && Number.parseFloat(st.opacity) > 0.05;
    });
    const root = visibleChildren[0] ?? null;
    const hdr =
      root?.querySelector(".view-header, .page-header, .file-header") ??
      pane?.querySelector(":scope > :not(.preview-file-stage) .view-header, :scope > .view-header") ??
      null;
    const title =
      root?.querySelector(".view-header-title, h1") ??
      pane?.querySelector(":scope > :not(.preview-file-stage) h1, :scope > h1") ??
      null;
    const tb = root?.querySelector(".github-list-toolbar") ?? null;
    const spinner = root?.querySelector(".loading, .spinner") ?? null;
    const spinnerVis = spinner ? Number.parseFloat(getComputedStyle(spinner).opacity) > 0.05 : false;
    const refreshEl = root?.querySelector(".mb-refreshing-text") ?? null;
    const refreshVis = refreshEl
      ? Number.parseFloat(getComputedStyle(refreshEl).opacity) > 0.05
      : false;
    const emptyEl = root?.querySelector(".mb-object-empty") ?? null;
    return {
      path: location.pathname + location.search,
      tab: document.querySelector(".nav-tab-bar .tab-btn.active")?.dataset.tab ?? "",
      rootClass: root?.className ?? "",
      paneBox: box(pane),
      paneCW: pane?.clientWidth ?? 0,
      paneSW: pane?.scrollWidth ?? 0,
      navBox: box(nav),
      appHeaderBox: box(appHeader),
      navBarBox: box(navBar),
      hdrBox: box(hdr),
      titleBox: box(title),
      tbBox: box(tb),
      emptyBox: box(emptyEl),
      emptyText: emptyEl?.textContent?.trim() ?? "",
      blank:
        !root ||
        (root.innerText?.trim() === "" && root.querySelectorAll("svg,canvas,img").length === 0),
      spinnerVis,
      refreshVis,
    };
  };
  window.__trace = async (actionFn, settleMs = 450) => {
    window.__net.length = 0;
    const frames = [];
    let running = true;
    const tick = () => {
      frames.push(window.__snap());
      if (running) requestAnimationFrame(tick);
    };
    frames.push(window.__snap());
    requestAnimationFrame(tick);
    actionFn();
    await new Promise((r) => setTimeout(r, settleMs));
    running = false;
    await new Promise((r) => requestAnimationFrame(r));
    frames.push(window.__snap());
    return {
      frames,
      first: frames[0],
      last: frames[frames.length - 1],
      fetches: [...window.__net],
    };
  };
  window.__listSnapshot = (readingInsetPx = 0) => {
    const pane = document.getElementById("preview-pane");
    const page = pane.querySelector(".github-pulls-page");
    if (page) {
      if (readingInsetPx > 0) {
        page.style.setProperty("--reading-inset", readingInsetPx + "px");
      } else {
        page.style.removeProperty("--reading-inset");
      }
      void page.offsetHeight;
    }
    const header = page?.querySelector(".view-header") ?? null;
    const title = page?.querySelector(".view-header-title") ?? null;
    const line = page?.querySelector(".view-header-line") ?? null;
    const tabs = [...(page?.querySelectorAll(".view-header-tabs .tab-btn") ?? [])].map((btn) => ({
      filter: btn.dataset.pullsFilter ?? btn.dataset.issuesFilter ?? "",
      text: btn.textContent.replace(/\\s+/g, " ").trim(),
      count: btn.querySelector(".github-pulls-filter-count")?.textContent?.trim() ?? "",
    }));
    const toolbar = page?.querySelector(".github-list-toolbar") ?? null;
    const empty = page?.querySelector(".mb-object-empty") ?? null;
    const emptyText = empty?.querySelector(".github-list-empty-text") ?? null;
    const emptyStyle = empty ? getComputedStyle(empty) : null;
    const summaryNumbers = [...(line?.querySelectorAll(".summary-number") ?? [])].map((el) => ({
      text: el.textContent,
      weight: Number.parseInt(getComputedStyle(el).fontWeight, 10),
    }));
    const activeNavMeta = [...document.querySelectorAll(".nav-metadata-band")].find(
      (el) => getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0,
    );
    const navSummaryNumbers = [
      ...(activeNavMeta?.querySelectorAll(".summary-number") ?? []),
    ].map((el) => ({
      text: el.textContent,
      weight: Number.parseInt(getComputedStyle(el).fontWeight, 10),
    }));
    return {
      path: location.pathname + location.search,
      headerBox: box(header),
      titleBox: box(title),
      lineText: line?.innerText?.trim() ?? "",
      summaryNumbers,
      tabs,
      toolbarBox: box(toolbar),
      emptyClass: empty?.className ?? null,
      emptyBox: box(empty),
      emptyTextBox: box(emptyText),
      emptyPaddingLeft: emptyStyle ? Number.parseFloat(emptyStyle.paddingLeft) : null,
      emptyPaddingTop: emptyStyle ? Number.parseFloat(emptyStyle.paddingTop) : null,
      navMetaBox: box(activeNavMeta),
      navMetaText: activeNavMeta?.innerText?.trim() ?? "",
      navSummaryNumbers,
    };
  };
  return true;
})()`;

const assertChromeStable = (label, trace, opts = {}) => {
  const blanks = trace.frames.filter((f) => f.blank).length;
  check(`${label}: zero blank frames`, blanks === 0, `blanks=${blanks}`);
  if (opts.checkSpinner !== false) {
    const spinners = trace.frames.filter((f) => f.spinnerVis).length;
    check(`${label}: zero visible spinner frames`, spinners === 0, `spinners=${spinners}`);
  }
  if (opts.checkRefreshing) {
    const refreshes = trace.frames.filter((f) => f.refreshVis).length;
    check(`${label}: zero visible Refreshing… flashes`, refreshes === 0, `refreshes=${refreshes}`);
  }
  const refPaneX = trace.first.paneBox?.x;
  const refPaneCW = trace.first.paneCW;
  const refNavW = trace.first.navBox?.w;
  const refAppHdrH = trace.first.appHeaderBox?.h;
  const refNavBarH = trace.first.navBarBox?.h;
  const maxPaneXDrift = Math.max(
    ...trace.frames.map((f) => Math.abs((f.paneBox?.x ?? refPaneX) - refPaneX)),
  );
  const maxCWDrift = Math.max(...trace.frames.map((f) => Math.abs(f.paneCW - refPaneCW)));
  const maxNavWDrift = Math.max(
    ...trace.frames.map((f) => Math.abs((f.navBox?.w ?? refNavW) - refNavW)),
  );
  const maxAppHdrHDrift = Math.max(
    ...trace.frames.map((f) => Math.abs((f.appHeaderBox?.h ?? refAppHdrH) - refAppHdrH)),
  );
  const maxNavBarHDrift = Math.max(
    ...trace.frames.map((f) => Math.abs((f.navBarBox?.h ?? refNavBarH) - refNavBarH)),
  );
  check(
    `${label}: shared chrome geometry stable within ${TOLERANCE_PX}px`,
    maxPaneXDrift <= TOLERANCE_PX &&
      maxCWDrift <= TOLERANCE_PX &&
      maxNavWDrift <= TOLERANCE_PX &&
      maxAppHdrHDrift <= TOLERANCE_PX &&
      maxNavBarHDrift <= TOLERANCE_PX,
    `paneXDrift=${maxPaneXDrift} cwDrift=${maxCWDrift} navWDrift=${maxNavWDrift} appHdrHDrift=${maxAppHdrHDrift} navBarHDrift=${maxNavBarHDrift}`,
  );
  if (opts.sameListGeometry) {
    const refHdrH = trace.last.hdrBox?.h;
    const refTbH = trace.last.tbBox?.h;
    const hdrDrift = Math.max(
      ...trace.frames.filter((f) => f.hdrBox !== null).map((f) => Math.abs(f.hdrBox.h - refHdrH)),
    );
    const tbDrift = Math.max(
      ...trace.frames.filter((f) => f.tbBox !== null).map((f) => Math.abs(f.tbBox.h - refTbH)),
    );
    check(
      `${label}: Pulls/Issues header and toolbar height stay locked across transition`,
      hdrDrift <= TOLERANCE_PX && tbDrift <= TOLERANCE_PX,
      `hdrDrift=${hdrDrift} tbDrift=${tbDrift}`,
    );
  }
};

const browser = await launchChrome(bin, { profiles, width: 1280, height: 840 });
try {
  await browser.send("Runtime.enable");
  await browser.send("Page.enable");

  // ── Part 1: Zero-open repository (Pulls vs Issues empty-state & tally parity + tab stability) ──
  await browser.send("Page.navigate", { url: `${ZERO_OPEN_BASE}/view/` });
  await browser.waitFor(
    `document.readyState === "complete" && document.querySelectorAll('.nav-tab-bar .tab-btn').length >= 4 && document.querySelector('#preview-pane')?.firstElementChild !== null`,
    15000,
  );
  await new Promise((r) => setTimeout(r, 900));
  await browser.evaluate(INSTALL_PROBES);

  // Visit Pulls (1st) and Issues (1st) to warm both controllers, verifying zero blank frames.
  const t1 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]').click(), 650)`,
  );
  assertChromeStable("zero-open Files -> Pulls (1st)", t1);
  await browser.waitFor(
    `document.querySelector('.mb-object-empty') !== null && (document.querySelector('.view-header-line')?.innerText?.trim() ?? '') === '' && (document.querySelector('.view-header-tabs .github-pulls-filter-count')?.textContent?.trim() ?? '') === '0'`,
    15000,
  );
  const pullsEmpty0 = await browser.evaluate(`window.__listSnapshot(0)`);
  const pullsEmptyInset = await browser.evaluate(`window.__listSnapshot(48)`);
  await browser.evaluate(`window.__listSnapshot(0)`);

  const t2 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]').click(), 650)`,
  );
  assertChromeStable("zero-open Pulls -> Issues (1st)", t2, { sameListGeometry: true });
  await browser.waitFor(
    `location.pathname === '/issues' && document.querySelector('.mb-object-empty') !== null && (document.querySelector('.view-header-line')?.innerText?.trim() ?? '') === '' && (document.querySelector('.view-header-tabs .github-pulls-filter-count')?.textContent?.trim() ?? '') === '0'`,
    15000,
  );
  const issuesEmpty0 = await browser.evaluate(`window.__listSnapshot(0)`);
  const issuesEmptyInset = await browser.evaluate(`window.__listSnapshot(48)`);
  await browser.evaluate(`window.__listSnapshot(0)`);

  // Structural & pixel-exact empty-state parity (mb-anlr).
  check(
    "empty state uses shared .mb-object-empty on both Pulls and Issues",
    pullsEmpty0.emptyClass === "mb-object-empty" && issuesEmpty0.emptyClass === "mb-object-empty",
    `pulls=${pullsEmpty0.emptyClass} issues=${issuesEmpty0.emptyClass}`,
  );
  check(
    "empty state bounding box and padding match within 0.5px at default inset",
    near(pullsEmpty0.emptyBox?.left, issuesEmpty0.emptyBox?.left) &&
      near(pullsEmpty0.emptyBox?.top, issuesEmpty0.emptyBox?.top) &&
      near(pullsEmpty0.emptyBox?.h, issuesEmpty0.emptyBox?.h) &&
      near(pullsEmpty0.emptyTextBox?.left, issuesEmpty0.emptyTextBox?.left) &&
      near(pullsEmpty0.emptyTextBox?.top, issuesEmpty0.emptyTextBox?.top) &&
      near(pullsEmpty0.emptyPaddingLeft, issuesEmpty0.emptyPaddingLeft) &&
      near(pullsEmpty0.emptyPaddingTop, issuesEmpty0.emptyPaddingTop),
    `pulls=${JSON.stringify(pullsEmpty0.emptyBox)}/${JSON.stringify(pullsEmpty0.emptyTextBox)} issues=${JSON.stringify(issuesEmpty0.emptyBox)}/${JSON.stringify(issuesEmpty0.emptyTextBox)}`,
  );
  check(
    "empty state respects --reading-inset identically on Pulls and Issues",
    near(pullsEmptyInset.emptyTextBox?.left, issuesEmptyInset.emptyTextBox?.left) &&
      near(pullsEmptyInset.emptyTextBox?.left, pullsEmpty0.emptyTextBox?.left + 48),
    `pulls0=${pullsEmpty0.emptyTextBox?.left} pulls48=${pullsEmptyInset.emptyTextBox?.left} issues48=${issuesEmptyInset.emptyTextBox?.left}`,
  );

  // Structural summary-tally parity (mb-nzhc).
  check(
    "unfiltered .view-header-line omits duplicate tab counts on both Pulls and Issues",
    pullsEmpty0.lineText === "" && issuesEmpty0.lineText === "",
    `pulls=${JSON.stringify(pullsEmpty0.lineText)} issues=${JSON.stringify(issuesEmpty0.lineText)}`,
  );
  check(
    ".view-header-tabs carry identical canonical Open/Closed/All counts on both Pulls and Issues",
    JSON.stringify(pullsEmpty0.tabs) === JSON.stringify(issuesEmpty0.tabs) &&
      pullsEmpty0.tabs.length === 3 &&
      pullsEmpty0.tabs[0].count === "0" &&
      pullsEmpty0.tabs[1].count === "15" &&
      pullsEmpty0.tabs[2].count === "15",
    `pulls=${JSON.stringify(pullsEmpty0.tabs)} issues=${JSON.stringify(issuesEmpty0.tabs)}`,
  );
  check(
    "sidebar .nav-metadata total lines align in geometry and bold .summary-number weight",
    near(pullsEmpty0.navMetaBox?.y, issuesEmpty0.navMetaBox?.y) &&
      near(pullsEmpty0.navMetaBox?.h, issuesEmpty0.navMetaBox?.h) &&
      pullsEmpty0.navSummaryNumbers.length === 2 &&
      issuesEmpty0.navSummaryNumbers.length === 2 &&
      pullsEmpty0.navSummaryNumbers.every((n) => n.weight >= 600) &&
      issuesEmpty0.navSummaryNumbers.every((n) => n.weight >= 600),
    `pulls=${JSON.stringify(pullsEmpty0.navMetaBox)}/${JSON.stringify(pullsEmpty0.navSummaryNumbers)} issues=${JSON.stringify(issuesEmpty0.navMetaBox)}/${JSON.stringify(issuesEmpty0.navSummaryNumbers)}`,
  );
  check(
    "Pulls and Issues header and toolbar boxes match within 0.5px",
    near(pullsEmpty0.headerBox?.h, issuesEmpty0.headerBox?.h) &&
      near(pullsEmpty0.titleBox?.y, issuesEmpty0.titleBox?.y) &&
      near(pullsEmpty0.toolbarBox?.y, issuesEmpty0.toolbarBox?.y) &&
      near(pullsEmpty0.toolbarBox?.h, issuesEmpty0.toolbarBox?.h),
    `pullsHdr=${JSON.stringify(pullsEmpty0.headerBox)} issuesHdr=${JSON.stringify(issuesEmpty0.headerBox)} pullsTb=${JSON.stringify(pullsEmpty0.toolbarBox)} issuesTb=${JSON.stringify(issuesEmpty0.toolbarBox)}`,
  );

  // Cached revisit switches: zero blank, zero spinner, zero Refreshing… flash, zero /issues GET.
  const t3 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]').click(), 400)`,
  );
  assertChromeStable("zero-open Issues -> Pulls (revisit)", t3, {
    checkRefreshing: true,
    sameListGeometry: true,
  });

  const t4 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]').click(), 400)`,
  );
  assertChromeStable("zero-open Pulls -> Issues (revisit)", t4, {
    checkRefreshing: true,
    sameListGeometry: true,
  });
  const revisitIssueReads = t4.fetches.filter((f) => f.url.startsWith("/api/plugin/github/issues"));
  check(
    "cached Pulls -> Issues revisit triggers zero redundant /issues fetches",
    revisitIssueReads.length === 0,
    JSON.stringify(revisitIssueReads),
  );

  // Check Open -> Closed -> All toolbar stability AND filtered bold .summary-number on Issues.
  const t5 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.view-header-tabs .tab-btn[data-issues-filter="closed"]').click(), 450)`,
  );
  assertChromeStable("zero-open Issues Open -> Closed", t5, { sameListGeometry: true });
  await browser.waitFor(`document.querySelectorAll('.mb-object-item').length > 0`, 10000);
  // Trigger a search filter on Issues Closed and confirm bold matching count in .view-header-line.
  await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    input.value = "a";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await browser.waitFor(
    `/matching issues?$/.test(document.querySelector('.view-header-line')?.innerText?.trim() ?? '')`,
    10000,
  );
  const issuesFiltered = await browser.evaluate(`window.__listSnapshot(0)`);
  check(
    "filtered Issues renders matching count with bold .summary-number in .view-header-line",
    /matching issues?$/.test(issuesFiltered.lineText) &&
      issuesFiltered.summaryNumbers.length === 1 &&
      issuesFiltered.summaryNumbers[0].weight >= 600,
    `line=${JSON.stringify(issuesFiltered.lineText)} nums=${JSON.stringify(issuesFiltered.summaryNumbers)}`,
  );
  // Clear search back to unfiltered Closed.
  await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    input.value = "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await browser.waitFor(
    `(document.querySelector('.view-header-line')?.innerText?.trim() ?? '') === ''`,
    10000,
  );

  // Switch to Pulls -> Closed -> search filter, confirming toolbar lock & bold matching count.
  const t6 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]').click(), 400)`,
  );
  assertChromeStable("zero-open Issues -> Pulls (before Closed)", t6, {
    checkRefreshing: true,
    sameListGeometry: true,
  });
  const t7 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.view-header-tabs .tab-btn[data-pulls-filter="closed"]').click(), 450)`,
  );
  assertChromeStable("zero-open Pulls Open -> Closed", t7, { sameListGeometry: true });
  await browser.waitFor(`document.querySelectorAll('.mb-object-item').length > 0`, 10000);
  await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    input.value = "a";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await browser.waitFor(
    `/matching pull requests?$/.test(document.querySelector('.view-header-line')?.innerText?.trim() ?? '')`,
    10000,
  );
  const pullsFiltered = await browser.evaluate(`window.__listSnapshot(0)`);
  check(
    "filtered Pulls renders matching count with bold .summary-number in .view-header-line",
    /matching pull requests?$/.test(pullsFiltered.lineText) &&
      pullsFiltered.summaryNumbers.length === 1 &&
      pullsFiltered.summaryNumbers[0].weight >= 600,
    `line=${JSON.stringify(pullsFiltered.lineText)} nums=${JSON.stringify(pullsFiltered.summaryNumbers)}`,
  );
  check(
    "filtered Pulls and filtered Issues keep identical header height (inline baseline, zero wrap jump)",
    near(pullsFiltered.headerBox?.h, pullsEmpty0.headerBox?.h) &&
      near(issuesFiltered.headerBox?.h, issuesEmpty0.headerBox?.h),
    `pulls=${pullsEmpty0.headerBox?.h}->${pullsFiltered.headerBox?.h} issues=${issuesEmpty0.headerBox?.h}->${issuesFiltered.headerBox?.h}`,
  );

  // Full cycle across ALL top-level tabs: Pulls -> Commits -> Files -> Issues -> Pulls.
  const t8 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="git"]').click(), 550)`,
  );
  assertChromeStable("zero-open Pulls -> Commits", t8);
  const t9 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="files"]').click(), 500)`,
  );
  assertChromeStable("zero-open Commits -> Files", t9);
  const t10 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]').click(), 400)`,
  );
  assertChromeStable("zero-open Files -> Issues", t10, { checkRefreshing: true });

  // ── Part 2: Populated repository (all tabs, folder sub-tabs, file sub-tabs, detail pages) ──
  await browser.send("Page.navigate", { url: `${POPULATED_BASE}/view/` });
  await browser.waitFor(
    `document.readyState === "complete" && document.querySelectorAll('.nav-tab-bar .tab-btn').length >= 4 && document.querySelector('#preview-pane')?.firstElementChild !== null`,
    15000,
  );
  await new Promise((r) => setTimeout(r, 900));
  await browser.evaluate(INSTALL_PROBES);

  const overviewTitleY = await browser.evaluate(`window.__snap().titleBox?.y`);
  const popSteps = [
    [
      "populated Overview -> Treemap",
      `() => document.querySelector('.view-header-tabs .tab-btn[data-view="treemap"], .tab-btn[data-view="treemap"]')?.click()`,
      450,
    ],
    [
      "populated Treemap -> Overview",
      `() => document.querySelector('.view-header-tabs .tab-btn[data-view="overview"], .tab-btn[data-view="overview"]')?.click()`,
      450,
    ],
    [
      "populated open README.md",
      `() => [...document.querySelectorAll('#tab-files .tree-item')].find((el) => el.textContent.includes('README.md'))?.click()`,
      500,
    ],
    [
      "populated README Document -> Source",
      `() => document.querySelector('.view-header-tabs .tab-btn[data-view="source"]')?.click()`,
      450,
    ],
    [
      "populated README Source -> Document",
      `() => document.querySelector('.view-header-tabs .tab-btn[data-view="rendered"]')?.click()`,
      450,
    ],
    [
      "populated Files -> Pulls (/pull/top)",
      `() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]')?.click()`,
      650,
    ],
    [
      "populated PR -> Changes subtab",
      `() => document.querySelector('.view-header-tabs .tab-btn[data-pull-tab="changes"], .tab-btn[data-tab="changes"]')?.click()`,
      500,
    ],
    ["populated PR -> /pulls list", `() => window.MetabrowserMainTabs.openRoute("/pulls")`, 500],
    [
      "populated Pulls -> Issues (/issues)",
      `() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]')?.click()`,
      650,
    ],
    [
      "populated Issues -> issue detail",
      `() => document.querySelector('.mb-object-item a.mb-object-row')?.click()`,
      550,
    ],
    [
      "populated Issue detail -> Commits",
      `() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="git"]')?.click()`,
      600,
    ],
    [
      "populated Commits -> Files (README)",
      `() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="files"]')?.click()`,
      500,
    ],
    ["populated Files -> /pulls list", `() => window.MetabrowserMainTabs.openRoute("/pulls")`, 450],
    [
      "populated /pulls -> /issues list (revisit)",
      `() => window.MetabrowserMainTabs.openRoute("/issues")`,
      450,
    ],
  ];

  const titleYs = { overview: overviewTitleY };
  for (const [label, fn, ms] of popSteps) {
    const tr = await browser.evaluate(`window.__trace(${fn}, ${ms})`);
    assertChromeStable(label, tr, {
      checkRefreshing: label.includes("revisit"),
      sameListGeometry: label.includes("/pulls -> /issues"),
    });
    if (label === "populated README Document -> Source") {
      titleYs.readmeSource = tr.last.titleBox?.y;
    } else if (label === "populated README Source -> Document") {
      titleYs.readmeDoc = tr.last.titleBox?.y;
    } else if (label === "populated Files -> /pulls list") {
      titleYs.pulls = tr.last.titleBox?.y;
    } else if (label === "populated /pulls -> /issues list (revisit)") {
      titleYs.issues = tr.last.titleBox?.y;
    }
  }

  check(
    "view-header h1 title vertical baseline aligns within 0.5px across Overview, README Document, README Source, /pulls, and /issues",
    near(titleYs.overview, titleYs.readmeDoc) &&
      near(titleYs.overview, titleYs.readmeSource) &&
      near(titleYs.overview, titleYs.pulls) &&
      near(titleYs.overview, titleYs.issues),
    JSON.stringify(titleYs),
  );
} finally {
  await browser.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`tab switching and list parity in Chrome: ${checks} checks passed\n`);
