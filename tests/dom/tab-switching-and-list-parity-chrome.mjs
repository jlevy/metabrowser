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
      if (
        c.classList.contains("preview-file-stage") ||
        c.dataset?.surfaceState === "suspended" ||
        c.dataset?.surfaceState === "staged"
      ) {
        return false;
      }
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
    const headingBoxEl =
      root?.querySelector(".view-header-title-group, .github-pull-title") ?? title;
    const eyebrowEl = root?.querySelector(".view-header-eyebrow") ?? null;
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
      headingBox: box(headingBoxEl),
      eyebrowBox: box(eyebrowEl),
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
  window.__clickVisible = (target, desc) => {
    const el = typeof target === "function" ? target() : document.querySelector(target);
    if (!el || !el.isConnected) {
      throw new Error("Missing click target (" + desc + "): " + String(target));
    }
    const st = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    if (st.display === "none" || st.visibility === "hidden" || rect.width <= 0 || rect.height <= 0) {
      throw new Error("Hidden click target (" + desc + "): rect=" + JSON.stringify(rect));
    }
    el.click();
    return true;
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
    const refreshFrames = trace.frames
      .slice(1)
      .map((f, i) => (f.refreshVis ? `${i + 1}/${trace.frames.length}:${f.path}` : null))
      .filter(Boolean);
    check(
      `${label}: zero visible Refreshing… flashes`,
      refreshFrames.length === 0,
      `refreshes=${refreshFrames.length} (${refreshFrames.join(",")})`,
    );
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
  await browser.waitFor(`!window.__snap().blank && !window.__snap().spinnerVis`, 15000);

  // Visit Pulls (1st) and Issues (1st) to warm both controllers, verifying zero blank frames.
  const t1 = await browser.evaluate(
    `window.__trace(() => document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]').click(), 650)`,
  );
  assertChromeStable("zero-open Files -> Pulls (1st)", t1);
  await browser.waitFor(
    `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .mb-object-empty') !== null && (document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-line')?.innerText?.trim() ?? '') === '' && (document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-tabs .github-pulls-filter-count')?.textContent?.trim() ?? '') === '0'`,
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
    `location.pathname === '/issues' && document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .mb-object-empty') !== null && (document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-line')?.innerText?.trim() ?? '') === '' && (document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-tabs .github-pulls-filter-count')?.textContent?.trim() ?? '') === '0'`,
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

  // A2 regression: filtered Closed -> Clear filters stays on /issues?state=closed with closed rows.
  await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    input.value = "zzzz_no_match";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await browser.waitFor(`location.search.includes('q=zzzz_no_match')`, 10000);
  await browser.evaluate(
    `window.__clickVisible('.view-header-tabs .tab-btn[data-issues-filter="closed"]', 'Issues Closed tab while filtered')`,
  );
  await browser.waitFor(
    `location.search.includes('state=closed') && location.search.includes('q=zzzz_no_match') && document.querySelector('.mb-object-empty button') !== null`,
    10000,
  );
  await browser.evaluate(
    `window.__clickVisible('.mb-object-empty button', 'Clear filters on filtered Closed /issues')`,
  );
  await browser.waitFor(
    `location.pathname + location.search === '/issues?state=closed' && document.querySelectorAll('.mb-object-item').length > 0 && document.querySelector('.mb-object-empty') === null`,
    10000,
  );
  const afterClearClosed = await browser.evaluate(`(() => {
    const openTab = document.querySelector('.view-header-tabs .tab-btn[data-issues-filter="open"]');
    const closedTab = document.querySelector('.view-header-tabs .tab-btn[data-issues-filter="closed"]');
    return {
      path: location.pathname + location.search,
      openActive: openTab?.classList.contains('active') ?? false,
      closedActive: closedTab?.classList.contains('active') ?? false,
      closedSelected: closedTab?.getAttribute('aria-selected') ?? null,
      rowCount: document.querySelectorAll('.mb-object-item').length,
      hasEmpty: document.querySelector('.mb-object-empty') !== null,
    };
  })()`);
  check(
    "clearing filters from filtered Closed /issues preserves Closed tab and renders closed issues",
    afterClearClosed.path === "/issues?state=closed" &&
      !afterClearClosed.openActive &&
      afterClearClosed.closedActive &&
      afterClearClosed.closedSelected === "true" &&
      afterClearClosed.rowCount > 0 &&
      !afterClearClosed.hasEmpty,
    JSON.stringify(afterClearClosed),
  );
  // Return to Open tab so the Open -> Closed trace below exercises that transition cleanly.
  await browser.evaluate(
    `window.__clickVisible('.view-header-tabs .tab-btn[data-issues-filter="open"]', 'Issues Open tab')`,
  );
  await browser.waitFor(
    `location.pathname + location.search === '/issues' && document.querySelector('.mb-object-empty') !== null`,
    10000,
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
    `/matching issues?$/.test(document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-line')?.innerText?.trim() ?? '')`,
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
    `(document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-line')?.innerText?.trim() ?? '') === ''`,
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
    `/matching pull requests?$/.test(document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] .view-header-line')?.innerText?.trim() ?? '')`,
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

  // A6 regression: clicking #nav-refresh once inside Cloud Status popover on unfiltered
  // /issues sends strictly 1 POST (run at the end of Part 1 so hidden-tab refresh waves
  // cannot affect cached-revisit checks).
  await browser.evaluate(`window.__clickVisible('#nav-network-btn', 'open cloud status popover')`);
  await browser.waitFor(`document.getElementById("network-status-panel")?.hidden === false`, 5000);
  await browser.evaluate(`window.__net.length = 0`);
  await browser.evaluate(`window.__clickVisible('#nav-refresh', 'nav refresh on /issues')`);
  await browser.waitFor(
    `window.__net.some((f) => f.method === "POST" && f.url.startsWith("/api/plugin/github/issues-refresh")) && document.getElementById("nav-refresh")?.dataset.refreshing !== "true"`,
    10000,
  );
  await browser.evaluate(`document.getElementById("nav-network-btn")?.click()`);
  await new Promise((r) => setTimeout(r, 250));
  const navRefreshPosts = await browser.evaluate(
    `window.__net.filter((f) => f.method === "POST" && f.url.startsWith("/api/plugin/github/issues-refresh"))`,
  );
  check(
    "#nav-refresh on unfiltered /issues sends strictly 1 POST /api/plugin/github/issues-refresh",
    navRefreshPosts.length === 1,
    JSON.stringify(navRefreshPosts),
  );

  // ── Part 2: Populated repository (all tabs, folder sub-tabs, file sub-tabs, detail pages) ──
  await browser.send("Page.navigate", { url: `${POPULATED_BASE}/view/` });
  await browser.waitFor(
    `document.readyState === "complete" && document.querySelectorAll('.nav-tab-bar .tab-btn').length >= 4 && document.querySelector('#preview-pane')?.firstElementChild !== null`,
    15000,
  );
  await new Promise((r) => setTimeout(r, 900));
  await browser.evaluate(INSTALL_PROBES);
  await browser.waitFor(`!window.__snap().blank && !window.__snap().spinnerVis`, 15000);

  const overviewTitleY = await browser.evaluate(`window.__snap().headingBox?.y`);
  const overviewEyebrowH = await browser.evaluate(`window.__snap().eyebrowBox?.h`);
  const ACTIVE_HOST = '#preview-pane > .preview-surface-host[data-surface-state="active"]';
  const popSteps = [
    {
      label: "populated Overview -> Treemap",
      action: `() => window.__clickVisible('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="treemap"]', 'Overview -> Treemap')`,
      ms: 450,
      verify: `(() => ({
        ok: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="treemap"]')?.classList.contains('active') === true &&
          document.querySelector('${ACTIVE_HOST} > [data-tab-content="treemap"][data-active-view="true"]') !== null,
        detail: {
          activeBtn: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
          activeView: document.querySelector('${ACTIVE_HOST} > [data-active-view="true"]')?.dataset.tabContent ?? null,
        },
      }))()`,
    },
    {
      label: "populated Treemap -> Overview",
      action: `() => window.__clickVisible('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="overview"]', 'Treemap -> Overview')`,
      ms: 450,
      verify: `(() => ({
        ok: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="overview"]')?.classList.contains('active') === true &&
          document.querySelector('${ACTIVE_HOST} > [data-tab-content="overview"][data-active-view="true"]') !== null,
        detail: {
          activeBtn: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
          activeView: document.querySelector('${ACTIVE_HOST} > [data-active-view="true"]')?.dataset.tabContent ?? null,
        },
      }))()`,
    },
    {
      label: "populated open README.md",
      action: `() => window.__clickVisible(() => [...document.querySelectorAll('#tab-files .tree-item')].find((el) => el.textContent.includes('README.md')), 'tree item README.md')`,
      ms: 500,
      verify: `(() => ({
        ok: location.pathname.endsWith('/README.md') &&
          document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="rendered"]')?.classList.contains('active') === true,
        detail: {
          path: location.pathname,
          activeBtn: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
        },
      }))()`,
    },
    {
      label: "populated README Document -> Source",
      action: `() => window.__clickVisible('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="source"]', 'README Document -> Source')`,
      ms: 450,
      verify: `(() => ({
        ok: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="source"]')?.classList.contains('active') === true &&
          document.querySelector('${ACTIVE_HOST} > [data-tab-content="source"][data-active-view="true"]') !== null,
        detail: {
          activeBtn: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
          activeView: document.querySelector('${ACTIVE_HOST} > [data-active-view="true"]')?.dataset.tabContent ?? null,
        },
      }))()`,
    },
    {
      label: "populated README Source -> Document",
      action: `() => window.__clickVisible('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="rendered"]', 'README Source -> Document')`,
      ms: 450,
      verify: `(() => ({
        ok: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn[data-tab="rendered"]')?.classList.contains('active') === true &&
          document.querySelector('${ACTIVE_HOST} > [data-tab-content="rendered"][data-active-view="true"]') !== null,
        detail: {
          activeBtn: document.querySelector('${ACTIVE_HOST} > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
          activeView: document.querySelector('${ACTIVE_HOST} > [data-active-view="true"]')?.dataset.tabContent ?? null,
        },
      }))()`,
    },
    {
      label: "populated Files -> Pulls (/pulls overview)",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="pulls"]', 'nav Pulls tab')`,
      ms: 650,
      verify: `(() => ({
        ok: location.pathname === '/pulls' &&
          document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() === 'Pull requests' &&
          document.querySelectorAll('#preview-pane .mb-object-item').length > 0 &&
          document.querySelectorAll('#tab-pulls .github-pulls-row.selected').length === 0,
        detail: {
          path: location.pathname,
          title: document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() ?? null,
          rows: document.querySelectorAll('#preview-pane .mb-object-item').length,
          selectedRows: document.querySelectorAll('#tab-pulls .github-pulls-row.selected').length,
        },
      }))()`,
    },
    {
      label: "populated /pulls -> PR detail",
      action: `() => window.__clickVisible('#preview-pane .mb-object-item a.mb-object-row', 'first PR row')`,
      ms: 650,
      verify: `(() => {
        const up = document.querySelector('#preview-pane .github-detail-eyebrow .folder-up[data-nav-route="/pulls"]');
        const pullsBtn = document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]');
        return {
          ok: /^\\/pull\\/\\d+$/.test(location.pathname) &&
            document.querySelector('#preview-pane .tab-btn[href$="/files"]') !== null &&
            up !== null &&
            pullsBtn?.getAttribute('data-tip-text') === 'Show all pull requests',
          detail: {
            path: location.pathname,
            hasEyebrowUp: up !== null,
            pullsTip: pullsBtn?.getAttribute('data-tip-text') ?? null,
          },
        };
      })()`,
    },
    {
      label: "populated PR -> Changes subtab",
      action: `() => window.__clickVisible('#preview-pane .tab-btn[href$="/files"]', 'PR -> Changes subtab')`,
      ms: 500,
      verify: `(() => {
        const filesTab = document.querySelector('#preview-pane .tab-btn[href$="/files"]');
        return {
          ok: /^\\/pull\\/\\d+\\/files$/.test(location.pathname) &&
            (filesTab?.classList.contains('active') === true || filesTab?.getAttribute('aria-selected') === 'true'),
          detail: {
            path: location.pathname,
            active: filesTab?.classList.contains('active') ?? null,
            ariaSelected: filesTab?.getAttribute('aria-selected') ?? null,
          },
        };
      })()`,
    },
    {
      label: "populated PR -> active Pulls tab re-click returns to /pulls",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="pulls"]', 'active Pulls tab re-click')`,
      ms: 550,
      verify: `(() => ({
        ok: location.pathname === '/pulls' &&
          document.querySelectorAll('#preview-pane .mb-object-item').length > 0 &&
          document.querySelectorAll('#tab-pulls .github-pulls-row.selected').length === 0 &&
          document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]')?.getAttribute('data-tip-text') === null,
        detail: {
          path: location.pathname,
          rows: document.querySelectorAll('#preview-pane .mb-object-item').length,
          selectedRows: document.querySelectorAll('#tab-pulls .github-pulls-row.selected').length,
          pullsTip: document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]')?.getAttribute('data-tip-text') ?? null,
        },
      }))()`,
    },
    {
      label: "populated /pulls -> PR detail -> eyebrow Up returns to /pulls",
      action: `() => window.__clickVisible('#preview-pane .mb-object-item a.mb-object-row', 'PR row for eyebrow check')`,
      ms: 550,
      verify: `(() => ({
        ok: /^\\/pull\\/\\d+$/.test(location.pathname) &&
          document.querySelector('#preview-pane .github-detail-eyebrow .folder-up[data-nav-route="/pulls"]') !== null,
        detail: { path: location.pathname },
      }))()`,
    },
    {
      label: "populated PR eyebrow Up button -> /pulls",
      action: `() => window.__clickVisible('#preview-pane .github-detail-eyebrow .folder-up[data-nav-route="/pulls"]', 'PR eyebrow Up')`,
      ms: 500,
      verify: `(() => ({
        ok: location.pathname === '/pulls' && document.querySelectorAll('#preview-pane .mb-object-item').length > 0,
        detail: { path: location.pathname, rows: document.querySelectorAll('#preview-pane .mb-object-item').length },
      }))()`,
    },
    {
      label: "populated Pulls -> Issues (/issues)",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="issues"]', 'nav Issues tab')`,
      ms: 650,
      verify: `(() => ({
        ok: location.pathname === '/issues' && document.querySelectorAll('#preview-pane .mb-object-item').length > 0,
        detail: { path: location.pathname, rows: document.querySelectorAll('#preview-pane .mb-object-item').length },
      }))()`,
    },
    {
      label: "populated Issues -> issue detail",
      action: `() => window.__clickVisible('#preview-pane .mb-object-item a.mb-object-row', 'first issue row')`,
      ms: 550,
      verify: `(() => {
        const up = document.querySelector('#preview-pane .github-detail-eyebrow .folder-up[data-nav-route="/issues"]');
        const issuesBtn = document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]');
        const selected = document.querySelector('#tab-issues .github-issues-row.selected');
        return {
          ok: /^\\/issue\\/\\d+$/.test(location.pathname) &&
            document.querySelector('#preview-pane .issue-host') !== null &&
            up !== null &&
            issuesBtn?.getAttribute('data-tip-text') === 'Show all issues' &&
            selected?.getAttribute('aria-current') === 'page',
          detail: {
            path: location.pathname,
            hasIssueHost: document.querySelector('#preview-pane .issue-host') !== null,
            hasEyebrowUp: up !== null,
            issuesTip: issuesBtn?.getAttribute('data-tip-text') ?? null,
            ariaCurrent: selected?.getAttribute('aria-current') ?? null,
          },
        };
      })()`,
    },
    {
      label: "populated Issue detail -> active Issues tab re-click returns to /issues",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="issues"]', 'active Issues tab re-click')`,
      ms: 550,
      verify: `(() => ({
        ok: location.pathname === '/issues' &&
          document.querySelectorAll('#preview-pane .mb-object-item').length > 0 &&
          document.querySelectorAll('#tab-issues .github-issues-row.selected').length === 0 &&
          document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]')?.getAttribute('data-tip-text') === null,
        detail: {
          path: location.pathname,
          rows: document.querySelectorAll('#preview-pane .mb-object-item').length,
          selectedRows: document.querySelectorAll('#tab-issues .github-issues-row.selected').length,
          issuesTip: document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]')?.getAttribute('data-tip-text') ?? null,
        },
      }))()`,
    },
    {
      label: "populated /issues -> issue detail for eyebrow check",
      action: `() => window.__clickVisible('#preview-pane .mb-object-item a.mb-object-row', 'issue row for eyebrow check')`,
      ms: 550,
      verify: `(() => ({
        ok: /^\\/issue\\/\\d+$/.test(location.pathname) &&
          document.querySelector('#preview-pane .github-detail-eyebrow .folder-up[data-nav-route="/issues"]') !== null,
        detail: { path: location.pathname },
      }))()`,
    },
    {
      label: "populated Issue detail -> Commits",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="git"]', 'nav Commits tab')`,
      ms: 600,
      verify: `(() => ({
        ok: document.querySelector('.nav-tab-bar .tab-btn[data-tab="git"]')?.classList.contains('active') === true &&
          document.querySelector('#tab-git') !== null &&
          getComputedStyle(document.querySelector('#tab-git')).display !== 'none',
        detail: {
          path: location.pathname,
          activeNav: document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab ?? null,
        },
      }))()`,
    },
    {
      label: "populated Commits -> Files (README)",
      action: `() => window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="files"]', 'nav Files tab')`,
      ms: 500,
      verify: `(() => ({
        ok: document.querySelector('.nav-tab-bar .tab-btn[data-tab="files"]')?.classList.contains('active') === true &&
          location.pathname.endsWith('/README.md'),
        detail: {
          path: location.pathname,
          activeNav: document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab ?? null,
        },
      }))()`,
    },
    {
      label: "populated Files -> /pulls list",
      action: `() => window.MetabrowserMainTabs.openRoute("/pulls")`,
      ms: 450,
      verify: `(() => ({
        ok: location.pathname === '/pulls' &&
          document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() === 'Pull requests',
        detail: {
          path: location.pathname,
          title: document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() ?? null,
        },
      }))()`,
    },
    {
      label: "populated /pulls -> /issues list (revisit)",
      action: `() => window.MetabrowserMainTabs.openRoute("/issues")`,
      ms: 450,
      verify: `(() => ({
        ok: location.pathname === '/issues' &&
          document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() === 'Issues',
        detail: {
          path: location.pathname,
          title: document.querySelector('#preview-pane .view-header-title')?.textContent?.trim() ?? null,
        },
      }))()`,
    },
  ];

  const titleYs = { overview: overviewTitleY };
  const eyebrowHs = { overview: overviewEyebrowH };
  for (const { label, action, ms, verify } of popSteps) {
    const tr = await browser.evaluate(`window.__trace(${action}, ${ms})`);
    assertChromeStable(label, tr, {
      checkRefreshing: label.includes("revisit"),
      sameListGeometry: label.includes("/pulls -> /issues"),
    });
    const post = await browser.evaluate(verify);
    check(
      `${label}: post-transition state verified`,
      post.ok === true,
      JSON.stringify(post.detail),
    );
    if (label === "populated README Document -> Source") {
      titleYs.readmeSource = tr.last.headingBox?.y;
      eyebrowHs.readmeSource = tr.last.eyebrowBox?.h;
    } else if (label === "populated README Source -> Document") {
      titleYs.readmeDoc = tr.last.headingBox?.y;
      eyebrowHs.readmeDoc = tr.last.eyebrowBox?.h;
    } else if (label === "populated /pulls -> PR detail") {
      titleYs.pullDetail = tr.last.headingBox?.y;
      eyebrowHs.pullDetail = tr.last.eyebrowBox?.h;
    } else if (label === "populated Issues -> issue detail") {
      titleYs.issueDetail = tr.last.headingBox?.y;
      eyebrowHs.issueDetail = tr.last.eyebrowBox?.h;
    } else if (label === "populated Files -> /pulls list") {
      titleYs.pulls = tr.last.headingBox?.y;
      eyebrowHs.pulls = tr.last.eyebrowBox?.h;
    } else if (label === "populated /pulls -> /issues list (revisit)") {
      titleYs.issues = tr.last.headingBox?.y;
      eyebrowHs.issues = tr.last.eyebrowBox?.h;
    }
  }

  check(
    "view-header h1 title vertical baseline and eyebrow height align within 0.5px across Overview, README Document, README Source, /pulls, /pull/<n>, /issues, and /issue/<n>",
    near(titleYs.overview, titleYs.readmeDoc) &&
      near(titleYs.overview, titleYs.readmeSource) &&
      near(titleYs.overview, titleYs.pulls) &&
      near(titleYs.overview, titleYs.pullDetail) &&
      near(titleYs.overview, titleYs.issues) &&
      near(titleYs.overview, titleYs.issueDetail) &&
      near(eyebrowHs.overview, eyebrowHs.readmeDoc) &&
      near(eyebrowHs.overview, eyebrowHs.pulls) &&
      near(eyebrowHs.overview, eyebrowHs.pullDetail) &&
      near(eyebrowHs.overview, eyebrowHs.issues) &&
      near(eyebrowHs.overview, eyebrowHs.issueDetail),
    JSON.stringify({ titleYs, eyebrowHs }),
  );

  // Verify `U` (header.parent) from an issue detail page returns to `/issues` and sidebar
  // state toggles on a filtered `/issues?q=...` keep query parameters intact.
  await browser.evaluate(
    `window.__clickVisible('#preview-pane .mb-object-item a.mb-object-row', 'open issue for U key')`,
  );
  await browser.waitFor(
    `/^\\/issue\\/\\d+$/.test(location.pathname) && !document.getElementById('preview-pane')?.classList.contains('preview-navigation-pending') && document.querySelector('${ACTIVE_HOST} > .issue-host > .github-detail-eyebrow .folder-up[data-nav-route="/issues"]') !== null`,
    10000,
  );
  await browser.evaluate(`document.activeElement?.blur?.()`);
  await browser.send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "u",
    code: "KeyU",
    windowsVirtualKeyCode: 85,
    text: "u",
  });
  await browser.send("Input.dispatchKeyEvent", {
    type: "keyUp",
    key: "u",
    code: "KeyU",
    windowsVirtualKeyCode: 85,
  });
  await browser.waitFor(
    `location.pathname === '/issues' && document.querySelectorAll('#preview-pane .mb-object-item').length > 0`,
    10000,
  );
  check("pressing U on /issue/<n> returns to /issues overview", true);

  const searchTypography = await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    const rootStyle = getComputedStyle(document.documentElement);
    const smallPx = Number.parseFloat(rootStyle.getPropertyValue('--ui-small-font-size'));
    const bodyPx = Number.parseFloat(rootStyle.getPropertyValue('--body-font-size'));
    const inputStyle = input ? getComputedStyle(input) : null;
    const placeholderStyle = input ? getComputedStyle(input, '::placeholder') : null;
    const probe = document.createElement('span');
    probe.style.color = 'var(--muted)';
    document.body.append(probe);
    const mutedColor = getComputedStyle(probe).color;
    probe.remove();
    return {
      smallPx,
      bodyPx,
      inputFontPx: inputStyle ? Number.parseFloat(inputStyle.fontSize) : null,
      placeholderFontPx: placeholderStyle ? Number.parseFloat(placeholderStyle.fontSize) : null,
      placeholderColor: placeholderStyle ? placeholderStyle.color : null,
      mutedColor,
      heightPx: input ? input.getBoundingClientRect().height : null,
    };
  })()`);
  check(
    "overview search box text and placeholder match --ui-small-font-size (<= body) with --muted placeholder",
    searchTypography.inputFontPx !== null &&
      near(searchTypography.inputFontPx, searchTypography.smallPx) &&
      searchTypography.inputFontPx <= searchTypography.bodyPx &&
      searchTypography.placeholderFontPx !== null &&
      near(searchTypography.placeholderFontPx, searchTypography.smallPx) &&
      searchTypography.placeholderColor === searchTypography.mutedColor &&
      searchTypography.heightPx !== null &&
      searchTypography.heightPx >= 27.5 &&
      searchTypography.heightPx <= 29,
    JSON.stringify(searchTypography),
  );

  await browser.evaluate(`(() => {
    const input = document.querySelector('.github-list-search-input');
    input.value = "a";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  await browser.waitFor(`location.search.includes('q=a')`, 10000);
  await browser.evaluate(
    `window.__clickVisible('#nav-toolbar-issues button[data-chip-value="closed"]', 'sidebar Closed chip while /issues filtered')`,
  );
  await browser.waitFor(
    `location.search.includes('state=closed') && location.search.includes('q=a')`,
    10000,
  );
  const syncedClosed = await browser.evaluate(`({
    search: location.search,
    pageClosedActive: document.querySelector('.view-header-tabs .tab-btn[data-issues-filter="closed"]')?.classList.contains('active') ?? false,
    sidebarClosedActive: document.querySelector('#nav-toolbar-issues button[data-chip-value="closed"]')?.classList.contains('active') ?? false,
  })`);
  check(
    "sidebar Closed toggle on filtered /issues preserves ?q= and syncs url, page, and sidebar state",
    syncedClosed.search.includes("state=closed") &&
      syncedClosed.search.includes("q=a") &&
      syncedClosed.pageClosedActive &&
      syncedClosed.sidebarClosedActive,
    JSON.stringify(syncedClosed),
  );
  await browser.evaluate(
    `window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="issues"]', 'active Issues tab resets filtered overview')`,
  );
  await browser.waitFor(`location.pathname + location.search === '/issues'`, 10000);
  const resetAfterActiveClick = await browser.evaluate(`({
    path: location.pathname + location.search,
    sidebarOpenActive: document.querySelector('#nav-toolbar-issues button[data-chip-value="open"]')?.classList.contains('active') ?? false,
  })`);
  check(
    "re-clicking active Issues tab on filtered overview resets to clean /issues and syncs sidebar to open",
    resetAfterActiveClick.path === "/issues" && resetAfterActiveClick.sidebarOpenActive,
    JSON.stringify(resetAfterActiveClick),
  );

  // Live server parity check: both Issues and Pulls sidebar `Open | Closed | All` choosers
  // must stay joined (`data-fit=null`, 0 px segment gap, single outer border) at default
  // 300 px sidebar width, and both must wrap cleanly to `data-fit="wrap"` at 180 px.
  const inspectLiveChooser = async (tab, toolbarId) => {
    await browser.evaluate(
      `window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="${tab}"]', 'switch to ${tab} for chooser check')`,
    );
    await browser.waitFor(
      `!document.getElementById(${JSON.stringify(toolbarId)})?.hidden && document.querySelectorAll('#${toolbarId} .chip-group .chip').length === 3`,
      10000,
    );
    return browser.evaluate(`(async () => {
      const pane = document.querySelector(".tree-pane");
      const group = document.querySelector("#${toolbarId} .chip-group");
      const waitFrames = () => new Promise((r) => {
        let k = 4;
        const next = () => (--k ? requestAnimationFrame(next) : r());
        requestAnimationFrame(next);
      });
      await waitFrames();
      const read = () => {
        const gs = getComputedStyle(group);
        const chips = [...group.querySelectorAll(".chip")].map((c) => {
          const r = c.getBoundingClientRect();
          const cs = getComputedStyle(c);
          return {
            left: +r.left.toFixed(2),
            right: +r.right.toFixed(2),
            top: +r.top.toFixed(2),
            borderTop: cs.borderTopWidth,
            radius: parseFloat(cs.borderTopLeftRadius),
          };
        });
        return {
          fit: group.getAttribute("data-fit"),
          groupBorder: gs.borderTopWidth,
          gaps: chips.slice(1).map((c, i) => +(c.left - chips[i].right).toFixed(2)),
          chips,
        };
      };
      const defaultState = read();
      const savedW = pane.style.width;
      pane.style.width = "180px";
      await waitFrames();
      const narrowFit = group.getAttribute("data-fit");
      pane.style.width = savedW;
      await waitFrames();
      const restoredFit = group.getAttribute("data-fit");
      return { defaultState, narrowFit, restoredFit };
    })()`);
  };
  for (const [tab, toolbarId] of [
    ["issues", "nav-toolbar-issues"],
    ["pulls", "nav-toolbar-pulls"],
  ]) {
    const res = await inspectLiveChooser(tab, toolbarId);
    const { defaultState, narrowFit, restoredFit } = res;
    const joinedOk =
      defaultState.fit === null &&
      defaultState.groupBorder === "1px" &&
      defaultState.chips.length === 3 &&
      defaultState.chips.every(
        (c) => c.borderTop === "0px" && c.radius === 0 && near(c.top, defaultState.chips[0].top),
      ) &&
      defaultState.gaps.every((g) => Math.abs(g) <= 0.5);
    check(
      `live ${tab} sidebar chooser stays joined at default 300px width and wraps at 180px`,
      joinedOk && narrowFit === "wrap" && restoredFit === null,
      JSON.stringify(res),
    );
  }
  await browser.evaluate(
    `window.__clickVisible('.nav-tab-bar .tab-btn[data-tab="issues"]', 'restore Issues tab')`,
  );
  await browser.waitFor(
    `location.pathname === '/issues' && document.querySelector('#preview-pane .mb-object-item a[href^="/issue/"]') !== null`,
    10000,
  );

  // Direct non-retained URL load of `/issue/<n>`: U binds on frame 0 and returns to `/issues`,
  // and `/issues` overview `owner/repo` eyebrow link renders without default underline.
  const firstIssueHref = await browser.evaluate(
    `document.querySelector('#preview-pane .mb-object-item a[href^="/issue/"]')?.getAttribute('href') ?? null`,
  );
  check("discovered an open issue href for direct-load U check", Boolean(firstIssueHref));
  if (firstIssueHref) {
    await browser.send("Page.navigate", { url: `${POPULATED_BASE}${firstIssueHref}` });
    await browser.waitFor(
      `document.readyState === "complete" && document.documentElement.dataset.shellToolsReady === "true" && document.querySelector('#preview-pane .github-detail-eyebrow .folder-up') !== null`,
      15000,
    );
    await browser.send("Input.dispatchKeyEvent", {
      type: "keyDown",
      key: "u",
      code: "KeyU",
      windowsVirtualKeyCode: 85,
    });
    await browser.send("Input.dispatchKeyEvent", {
      type: "keyUp",
      key: "u",
      code: "KeyU",
      windowsVirtualKeyCode: 85,
    });
    await browser.waitFor(
      `location.pathname === '/issues' && document.querySelectorAll('#preview-pane .mb-object-item').length > 0`,
      10000,
    );
    const eyebrowTextDeco = await browser.evaluate(
      `getComputedStyle(document.querySelector('.view-header-eyebrow a.folder-crumb')).textDecorationLine`,
    );
    check(
      "direct non-retained /issue/<n> load binds U and /issues overview eyebrow crumb has no underline",
      eyebrowTextDeco === "none",
      `textDecorationLine=${eyebrowTextDeco}`,
    );
  }

  // PR-number redirect through `/issue/<pr>`: redirecting `/issue/<pr>` -> `/pull/<pr>` must
  // replace history and never poison the Issues tab's remembered destination so clicking
  // Issues from `/pull/<pr>` stays on Issues instead of flickering and reverting to Pulls.
  await browser.evaluate(
    `document.querySelector('.nav-tab-bar .tab-btn[data-tab="pulls"]').click()`,
  );
  await browser.waitFor(
    `document.querySelector('#preview-pane .mb-object-item a[href^="/pull/"]') !== null`,
    10000,
  );
  const firstPrNumber = await browser.evaluate(
    `(() => {
      const href = document.querySelector('#preview-pane .mb-object-item a[href^="/pull/"]')?.getAttribute('href') ?? '';
      const m = /^\\/pull\\/([1-9][0-9]*)/.exec(href);
      return m ? Number(m[1]) : null;
    })()`,
  );
  check("discovered a PR number for /issue/<pr> redirect check", Boolean(firstPrNumber));
  if (firstPrNumber) {
    // (a) Direct load of `/issue/<pr>` -> redirects to `/pull/<pr>` -> clicking Issues opens `/issues`.
    await browser.send("Page.navigate", { url: `${POPULATED_BASE}/issue/${firstPrNumber}` });
    await browser.waitFor(
      `location.pathname === '/pull/${firstPrNumber}' && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'pulls' && document.documentElement.dataset.shellToolsReady === 'true'`,
      15000,
    );
    await browser.evaluate(
      `document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]').click()`,
    );
    await browser.waitFor(
      `location.pathname === '/issues' && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'issues' && document.querySelector('#preview-pane .mb-object-item') !== null`,
      10000,
    );
    await new Promise((r) => setTimeout(r, 200));
    const afterDirectRedirect = await browser.evaluate(`({
      pathname: location.pathname,
      tab: document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab ?? '',
      hasRows: document.querySelector('#preview-pane .mb-object-item') !== null,
    })`);
    check(
      "clicking Issues after direct /issue/<pr> redirect lands and stays on /issues",
      afterDirectRedirect.pathname === "/issues" &&
        afterDirectRedirect.tab === "issues" &&
        afterDirectRedirect.hasRows,
      JSON.stringify(afterDirectRedirect),
    );

    // (b) SPA navigation from an open issue to `/issue/<pr>` -> redirects to `/pull/<pr>`
    //     without pushing a Back trap -> clicking Issues returns to the prior issue cleanly,
    //     and `history.back()` from `/pull/<pr>` returns to the prior issue without bouncing.
    if (firstIssueHref) {
      await browser.evaluate(
        `window.MetabrowserMainTabs.openRoute(${JSON.stringify(firstIssueHref)})`,
      );
      await browser.waitFor(
        `location.pathname === ${JSON.stringify(firstIssueHref)} && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'issues' && document.querySelector('#preview-pane .github-detail-eyebrow') !== null`,
        10000,
      );
      const histBefore = await browser.evaluate(`history.length`);
      await browser.evaluate(
        `window.MetabrowserMainTabs.openRoute(${JSON.stringify(`/issue/${firstPrNumber}`)})`,
      );
      await browser.waitFor(
        `location.pathname === '/pull/${firstPrNumber}' && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'pulls'`,
        10000,
      );
      const histAfter = await browser.evaluate(`history.length`);
      if (histBefore < 50) {
        check(
          "SPA /issue/<pr> redirect replaces its own entry instead of pushing an extra history entry",
          histAfter === histBefore + 1,
          `before=${histBefore}, after=${histAfter}`,
        );
      }
      await browser.evaluate(
        `document.querySelector('.nav-tab-bar .tab-btn[data-tab="issues"]').click()`,
      );
      await browser.waitFor(
        `location.pathname === ${JSON.stringify(firstIssueHref)} && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'issues' && document.querySelector('#preview-pane .github-detail-eyebrow') !== null`,
        10000,
      );
      await new Promise((r) => setTimeout(r, 200));
      const afterSpaRedirect = await browser.evaluate(`({
        pathname: location.pathname,
        tab: document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab ?? '',
        hasDetail: document.querySelector('#preview-pane .github-detail-eyebrow') !== null,
      })`);
      check(
        "clicking Issues after SPA /issue/<pr> redirect restores prior issue and never reverts to Pulls",
        afterSpaRedirect.pathname === firstIssueHref &&
          afterSpaRedirect.tab === "issues" &&
          afterSpaRedirect.hasDetail,
        JSON.stringify(afterSpaRedirect),
      );

      // Re-entering `/issue/<pr>` redirects again cleanly (no cached blank surface) and
      // `history.back()` returns directly to `firstIssueHref` without a Back-button redirect trap.
      await browser.evaluate(
        `window.MetabrowserMainTabs.openRoute(${JSON.stringify(`/issue/${firstPrNumber}`)})`,
      );
      await browser.waitFor(
        `location.pathname === '/pull/${firstPrNumber}' && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'pulls'`,
        10000,
      );
      await browser.evaluate(`history.back()`);
      await browser.waitFor(
        `location.pathname === ${JSON.stringify(firstIssueHref)} && document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab === 'issues' && document.querySelector('#preview-pane .github-detail-eyebrow') !== null`,
        10000,
      );
      await new Promise((r) => setTimeout(r, 200));
      const afterHistoryBack = await browser.evaluate(`({
        pathname: location.pathname,
        tab: document.querySelector('.nav-tab-bar .tab-btn.active')?.dataset.tab ?? '',
        hasDetail: document.querySelector('#preview-pane .github-detail-eyebrow') !== null,
      })`);
      check(
        "history.back() after /issue/<pr> redirect returns to prior issue without bouncing back to Pulls",
        afterHistoryBack.pathname === firstIssueHref &&
          afterHistoryBack.tab === "issues" &&
          afterHistoryBack.hasDetail,
        JSON.stringify(afterHistoryBack),
      );
    }
  }
} finally {
  await browser.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`tab switching and list parity in Chrome: ${checks} checks passed\n`);
