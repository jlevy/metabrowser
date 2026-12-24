// `Activity` (`Y`) root folder view, Overview `Recent Activity` upgrade, `.view-header`
// release chip handoff, `Contributors` -> `Activity` contributor filter handoff, GitHub
// `/pulse` counterpart routing, and offline/isolation guarantees verified in headless Chrome
// against live `metab` servers (GitHub checkout + subfolder, local-only Git repo, plain folder).
//
//   node tests/dom/activity-chrome.mjs <profile dir> <plan json>
import assert from "node:assert/strict";
import path from "node:path";

const HERE = import.meta.dirname;
const { launchBrowser, driver } = await import(
  path.resolve(HERE, "../../explorations/performance-loop/transitions-recorder.mjs")
);

const [profileDir, planJson] = process.argv.slice(2);
if (!profileDir || !planJson) {
  throw new Error("usage: activity-chrome.mjs <profile dir> <plan json>");
}

const { githubBase, localGitBase, plainFolderBase, budgets } = JSON.parse(planJson);
const AVATAR_SVG_B64 = Buffer.from(
  '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#4f6d9a"/></svg>',
  "utf8",
).toString("base64");

function phase(name) {
  process.stderr.write(`phase ${name} ${Math.round(performance.now())}\n`);
}

async function within(name, budget, work) {
  const message = `phase ${name} ran out of its ${budget} s budget`;
  let timer;
  const expired = new Promise((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error(message)), budget * 1000);
  });
  try {
    const value = await Promise.race([work(message), expired]);
    phase(name);
    return value;
  } finally {
    clearTimeout(timer);
  }
}

const COMMITTED_VIEW = `(() => {
  const pane = document.querySelector(".preview-pane");
  if (!pane || pane.querySelector(":scope > .preview-file-stage")) {
    return null;
  }
  const tab = pane.querySelector(":scope > .tab-bar > .tab-btn.active");
  const view = pane.querySelector(':scope > [data-active-view="true"]');
  return tab && view && tab.dataset.tab === view.dataset.tabContent ? { pane, tab, view } : null;
})()`;

const MEASURE_ACTIVITY = `(() => {
  const shown = ${COMMITTED_VIEW};
  if (!shown || shown.tab.dataset.tab !== "activity") {
    return null;
  }
  const { pane, view } = shown;
  const counterpartHref =
    pane.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href") ?? null;
  const kpiCards = [...view.querySelectorAll(".folder-activity-kpi")].map((el) =>
    el.textContent?.replace(/\\s+/g, " ").trim() ?? "",
  );
  const cadenceSlots = view.querySelectorAll(".folder-activity-cadence-slot").length;
  const stackedCommitBars = view.querySelectorAll(".pulse-commit-bar-slot").length;
  const stackedAddSegs = view.querySelectorAll(".pulse-commit-seg-add").length;
  const stackedDelSegs = view.querySelectorAll(".pulse-commit-seg-del").length;
  const prBrackets = [...view.querySelectorAll(".pulse-commit-bracket--pr")].map((el) => ({
    href: el.getAttribute("href"),
    text: el.textContent?.trim() ?? "",
    tip: el.getAttribute("data-tip-text") ?? "",
  }));
  const timelineMode =
    view.querySelector(".folder-activity-timeline")?.getAttribute("data-timeline-mode") ?? null;
  const cadenceCaption =
    view.querySelector(".folder-activity-cadence-caption")?.textContent?.trim() ?? null;
  const weekdayCaption =
    view.querySelector(".folder-activity-weekday-caption")?.textContent?.trim() ?? null;
  const visibleAxisTicks = [
    ...view.querySelectorAll(".folder-activity-axis-labels .pulse-timeline-tick"),
  ]
    .filter((el) => getComputedStyle(el).display !== "none")
    .map((el) => {
      const r = el.getBoundingClientRect();
      return { text: el.textContent?.trim() ?? "", left: r.left, right: r.right };
    });
  const weekdayCols = view.querySelectorAll(".folder-activity-weekday-col").length;
  const firstCadenceBar =
    view.querySelector(".pulse-commit-seg-add") ??
    view.querySelector(".folder-activity-cadence-slot .folder-activity-bar-active");
  const releaseTags = [
    ...view.querySelectorAll(".folder-activity-releases button.git-ref.git-ref-tag[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const branchNames = [
    ...view.querySelectorAll(".folder-activity-branches-list button.git-ref[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const tagNames = [
    ...view.querySelectorAll(".folder-activity-tags-list button.git-ref.git-ref-tag[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const branchPrLines = [...view.querySelectorAll(".folder-activity-ref-pull")].map((el) => ({
    text: el.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    href: el.getAttribute("href"),
    state: el.getAttribute("data-pull-state"),
  }));
  const adHocPinBtnCount = [...view.querySelectorAll("button")].filter((b) =>
    /^View (?:branch|tag)$/i.test(b.textContent?.trim() ?? ""),
  ).length;
  const branchesColEl = view.querySelector('[data-refs-column="branches"]');
  const tagsColEl = view.querySelector('[data-refs-column="tags"]');
  const branchesColRect = branchesColEl?.getBoundingClientRect() ?? null;
  const tagsColRect = tagsColEl?.getBoundingClientRect() ?? null;
  const refsLayout =
    branchesColRect && tagsColRect
      ? {
          sideBySide:
            tagsColRect.left >= branchesColRect.right - 1 &&
            Math.abs(tagsColRect.top - branchesColRect.top) <= 4,
          stacked: tagsColRect.top >= branchesColRect.bottom - 1,
        }
      : null;
  const sectionHeadings = [...view.querySelectorAll(".mb-object-section-heading")].map((el) =>
    el.textContent?.trim() ?? "",
  );
  const feedRowCount = view.querySelectorAll(".mb-object-item").length;
  const visibleDisclosures = [...view.querySelectorAll(".mb-object-disclosure")].filter(
    (b) => !b.hidden && getComputedStyle(b).display !== "none",
  ).length;
  const loadMoreVisible = Boolean(
    view.querySelector(".folder-activity-load-more") &&
      !view.querySelector(".folder-activity-pagination")?.hidden,
  );
  // Single scroll owner check: no descendant inside Band 3 feed creates a nested vertical scrollbox.
  const feedBand = view.querySelector(".folder-activity-feed");
  let nestedScrollboxes = 0;
  if (feedBand) {
    for (const el of [feedBand, ...feedBand.querySelectorAll("*")]) {
      const style = getComputedStyle(el);
      if (
        (style.overflowY === "auto" || style.overflowY === "scroll") &&
        el.scrollHeight > el.clientHeight + 2
      ) {
        nestedScrollboxes += 1;
      }
    }
  }
  const kindChips = [...view.querySelectorAll(".folder-activity-kind-chip")].map((el) => ({
    value: el.getAttribute("data-chip-value"),
    checked: el.getAttribute("aria-checked"),
    text: el.textContent?.trim() ?? "",
  }));
  const bucketChip = view.querySelector(".folder-activity-bucket-chip")?.textContent?.trim() ?? null;
  const actorChip = view.querySelector(".folder-activity-actor-chip")?.textContent?.trim() ?? null;
  const toolbarHasRefresh = [...view.querySelectorAll(".folder-activity-toolbar button")].some(
    (b) => (b.textContent?.trim().toLowerCase() ?? "") === "refresh",
  );
  const releasesToggle = view.querySelector(
    ".folder-activity-releases .folder-activity-section-toggle",
  );
  const releasesToggleStyle = releasesToggle ? getComputedStyle(releasesToggle) : null;
  const releasesSec = view.querySelector(".folder-activity-releases");
  const refsSec = view.querySelector(".folder-activity-refs");
  const noticeCount = view.querySelectorAll(".notice").length;
  return {
    theme: document.documentElement.getAttribute("data-theme") || "light",
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    counterpartHref,
    kpiCount: kpiCards.length,
    kpiCards,
    cadenceSlots,
    stackedCommitBars,
    stackedAddSegs,
    stackedDelSegs,
    prBrackets,
    timelineMode,
    cadenceCaption,
    weekdayCaption,
    visibleAxisTicks,
    weekdayCols,
    releaseTags,
    releasesHidden: releasesSec ? releasesSec.hidden : true,
    releasesShowAllVisible: Boolean(view.querySelector(".folder-activity-releases-show-all")),
    branchNames,
    tagNames,
    branchPrLines,
    adHocPinBtnCount,
    refsDataSection: refsSec?.getAttribute("data-section") ?? null,
    refsLayout,
    sectionHeadings,
    feedRowCount,
    visibleDisclosures,
    loadMoreVisible,
    nestedScrollboxes,
    kindChips,
    bucketChip,
    actorChip,
    toolbarHasRefresh,
    noticeCount,
    releasesDataSection: releasesSec?.getAttribute("data-section") ?? null,
    releasesStaticIdCount: document.querySelectorAll("#activity-releases").length,
    releasesToggleControls: releasesToggle?.getAttribute("aria-controls") ?? null,
    releasesToggleBg: releasesToggleStyle?.backgroundColor ?? null,
    releasesToggleBorderWidth: releasesToggleStyle?.borderTopWidth ?? null,
    colors: {
      bg: getComputedStyle(document.body).backgroundColor,
      text: getComputedStyle(document.body).color,
      barBg: firstCadenceBar ? getComputedStyle(firstCadenceBar).backgroundColor : null,
    },
  };
})()`;

phase("imported");
const browser = await within("chrome", budgets.chrome, () =>
  launchBrowser({
    profileDir,
    width: 1920,
    height: 900,
    extraArgs: process.platform === "linux" ? ["--no-sandbox"] : [],
    endpointTimeoutMs: budgets.chrome * 1000,
  }),
);
const d = driver(browser);
const cdp = browser.page;

async function navigate(url) {
  await cdp.send("Page.navigate", { url });
}

async function resize(width, height) {
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: false,
  });
}

async function press(key) {
  assert.ok(
    await d.waitFor(
      `document.documentElement?.dataset.shellToolsReady === "true"`,
      budgets.interact * 1000,
    ),
    `shell-tools keyboard shortcuts were not ready before pressing ${JSON.stringify(key)}`,
  );
  await d.evaluate(
    `if (document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) { document.activeElement.blur(); }`,
  );
  const letter = /^[a-z]$/.test(key);
  const code = letter ? `Key${key.toUpperCase()}` : `Digit${key}`;
  const windowsVirtualKeyCode = key.toUpperCase().charCodeAt(0);
  await cdp.send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key,
    code,
    windowsVirtualKeyCode,
    text: key,
  });
  await cdp.send("Input.dispatchKeyEvent", {
    type: "keyUp",
    key,
    code,
    windowsVirtualKeyCode,
  });
  await d.frames(2);
}

function reach(name, expression) {
  return within(name, budgets[name], async (message) => {
    const ok = await d.waitFor(expression, Math.max(1000, (budgets[name] - 2) * 1000));
    if (!ok) {
      const diag = await d
        .evaluate(`(() => ({
          url: location.href,
          activeTab: document.querySelector(".preview-pane > .tab-bar > .tab-btn.active")?.dataset.tab ?? null,
          tabs: [...document.querySelectorAll(".preview-pane > .tab-bar > .tab-btn")].map((b) => b.dataset.tab),
          counterpart: document.querySelector(".preview-pane > .view-header .counterpart-open")?.getAttribute("href") ?? null,
          feedRows: document.querySelectorAll(".mb-object-item").length,
          releases: [...document.querySelectorAll(".folder-activity-releases button.git-ref")].map((e) => e.textContent),
          tags: [...document.querySelectorAll(".folder-activity-tags-list button.git-ref")].map((e) => e.textContent),
          notices: [...document.querySelectorAll(".notice")].map((n) => n.textContent?.trim()),
        }))()`)
        .catch((err) => ({ evalError: String(err) }));
      assert.fail(
        `${message} (diag=${JSON.stringify(diag)}, exceptions=${JSON.stringify(browser.exceptions)})`,
      );
    }
  });
}

let failure = null;
const report = {};

try {
  await cdp.send("Network.enable");
  const recordedUrls = [];
  cdp.on("Network.requestWillBeSent", (params) => {
    if (params?.request?.url) {
      recordedUrls.push(params.request.url);
    }
  });

  // Intercept external GitHub avatar requests deterministically with a local SVG.
  await cdp.send("Fetch.enable", {
    patterns: [{ urlPattern: "https://avatars.githubusercontent.com/*", requestStage: "Request" }],
  });
  cdp.on("Fetch.requestPaused", async (params) => {
    try {
      await cdp.send("Fetch.fulfillRequest", {
        requestId: params.requestId,
        responseCode: 200,
        responseHeaders: [
          { name: "content-type", value: "image/svg+xml" },
          { name: "access-control-allow-origin", value: "*" },
          { name: "cache-control", value: "public, max-age=3600" },
        ],
        body: AVATAR_SVG_B64,
      });
    } catch {
      // Ignore if target closed.
    }
  });

  // ── 1. GitHub checkout root Overview -> Full activity / header release chip / Activity tab ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/`));
  await reach(
    "github_overview_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      if (!shown || shown.tab.dataset.tab !== "overview") return false;
      const fullLink = shown.view.querySelector(".repo-pulse-full-activity");
      const spark = shown.view.querySelector(".repo-pulse-sparkline");
      const releaseLink = shown.pane.querySelector('a[href="/view/#activity-releases"]');
      const recentItems = shown.view.querySelectorAll(".repo-pulse-activity-row").length;
      return Boolean(fullLink && spark && releaseLink && recentItems > 0);
    })()`,
  );

  const overviewCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const subheadings = [...shown.view.querySelectorAll(".repo-pulse-col-heading")];
    const tabs = [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab);
    return {
      tabs,
      fullActivityHref: shown.view.querySelector(".repo-pulse-full-activity")?.getAttribute("href"),
      recentHeadingHasTally: (subheadings[1]?.innerHTML ?? "").includes("heading-tally"),
      recentTitles: [...shown.view.querySelectorAll(".repo-pulse-activity-title")].map((e) => e.textContent?.trim()),
      headerReleaseHref: shown.pane.querySelector('a[href="/view/#activity-releases"]')?.getAttribute("href"),
      overviewReleasesCountHref: shown.view.querySelector(".repo-pulse-count-releases")?.getAttribute("href"),
      overviewRailReleaseHref: shown.view.querySelector(".repo-pulse-rail-release-link")?.getAttribute("href"),
    };
  })()`);
  assert.deepEqual(
    overviewCheck.tabs.slice(0, 4),
    ["overview", "activity", "contributors", "treemap"],
    `expected tab order Overview · Activity · Contributors · Treemap, got ${JSON.stringify(overviewCheck.tabs)}`,
  );
  assert.equal(overviewCheck.fullActivityHref, "/view/#activity");
  assert.equal(overviewCheck.recentHeadingHasTally, false);
  assert.equal(overviewCheck.headerReleaseHref, "/view/#activity-releases");
  assert.equal(overviewCheck.overviewReleasesCountHref, "/view/#activity-releases");
  assert.equal(overviewCheck.overviewRailReleaseHref, "/view/#activity-releases");
  report.overview = overviewCheck;

  // Click root `.view-header` latest release chip -> opens Activity at `#activity-releases`.
  await d.evaluate(`document.querySelector('a[href="/view/#activity-releases"]').click()`);
  await reach(
    "github_activity_ready",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(
        m &&
          m.counterpartHref === "https://github.com/octo/demo/pulse" &&
          m.releaseTags.includes("v1.2.0") &&
          m.releaseTags.length === 5 &&
          m.releasesShowAllVisible &&
          m.branchNames.includes("trunk") &&
          m.tagNames.includes("v1.0.0") &&
          m.branchPrLines.some((c) => c.href === "/pull/42") &&
          m.feedRowCount >= 10 &&
          m.visibleDisclosures >= 1 &&
          m.weekdayCols === 7 &&
          m.stackedCommitBars > 0 &&
          m.prBrackets.some((b) => b.href === "/pull/41"),
      );
    })()`,
  );

  const light = await d.evaluate(MEASURE_ACTIVITY);
  assert.equal(light.toolbarHasRefresh, false, "Activity toolbar must not render a Refresh button");
  assert.equal(
    light.adHocPinBtnCount,
    0,
    "Activity must never render ad-hoc 'View branch' or 'View tag' buttons",
  );
  assert.equal(
    light.releasesDataSection,
    "activity-releases",
    "Releases section must use data-section='activity-releases'",
  );
  assert.equal(
    light.refsDataSection,
    "activity-refs",
    "Branches and Tags section must use data-section='activity-refs'",
  );
  assert.equal(
    light.refsLayout?.sideBySide,
    true,
    `Wide viewport must render Branches | Tags side by side: ${JSON.stringify(light.refsLayout)}`,
  );
  assert.equal(
    light.releasesStaticIdCount,
    0,
    "Activity must not emit duplicate #activity-releases id",
  );
  assert.ok(light.releasesToggleControls, "Releases section toggle must declare aria-controls");
  assert.equal(
    light.releasesToggleBg,
    "rgba(0, 0, 0, 0)",
    "Activity section-disclosure-trigger must strip native OS button background",
  );
  assert.equal(
    light.releasesToggleBorderWidth,
    "0px",
    "Activity section-disclosure-trigger must strip native OS button border",
  );
  assert.equal(
    light.noticeCount,
    0,
    `unexpected notices on signed-in GitHub repo: ${light.noticeCount}`,
  );
  assert.equal(light.nestedScrollboxes, 0, "Band 3 feed must not create a nested scrollbox");
  assert.ok(light.paneOverflowPx <= 1, `wide viewport overflowed by ${light.paneOverflowPx}px`);
  assert.equal(light.weekdayCols, 7, "expected 7 Mon-Sun weekday columns");
  assert.equal(
    light.timelineMode,
    "commits",
    "bounded 30d window must upgrade to stacked commit bars",
  );
  assert.ok(
    light.stackedCommitBars > 0 && light.stackedAddSegs > 0 && light.stackedDelSegs > 0,
    `expected stacked commit add and del segments, got bars=${light.stackedCommitBars} add=${light.stackedAddSegs} del=${light.stackedDelSegs}`,
  );
  assert.ok(
    light.prBrackets.some((b) => b.href === "/pull/41"),
    `expected pull request #41 grouping bracket under commit bars, got: ${JSON.stringify(light.prBrackets)}`,
  );
  assert.ok(
    light.cadenceCaption?.includes("commits · additions / deletions / merges"),
    `expected explicit Activity stacked commit caption, got: ${light.cadenceCaption}`,
  );
  assert.ok(
    light.weekdayCaption?.startsWith("Commits by weekday"),
    `expected explicit Activity weekday caption, got: ${light.weekdayCaption}`,
  );
  assert.ok(
    light.visibleAxisTicks.length >= 3,
    `expected >= 3 visible Activity axis ticks, got: ${JSON.stringify(light.visibleAxisTicks)}`,
  );
  for (let i = 1; i < light.visibleAxisTicks.length; i += 1) {
    assert.ok(
      light.visibleAxisTicks[i].left >= light.visibleAxisTicks[i - 1].right - 0.5,
      `Activity wide axis ticks overlapped: ${JSON.stringify(light.visibleAxisTicks)}`,
    );
  }
  assert.ok(
    light.sectionHeadings.length >= 2,
    `expected day section headings, got ${JSON.stringify(light.sectionHeadings)}`,
  );
  assert.ok(light.visibleDisclosures >= 1, "expected at least one expandable clumped update row");
  assert.equal(light.loadMoreVisible, true, "expected Load more pagination button on >50 rows");

  // A2: Real Chromium layout verification for dense `n = 200` single-commit PR brackets across
  // both wide (800px) and narrow (500px) hosts: zero horizontal overflow and every micro bracket
  // keeps height >= 8px (never collapsing to 2px or overflowing 2.5–3.6px grid columns).
  const dense200Layout = await d.evaluate(`(async () => {
    const pulseCssHref =
      document.querySelector('link[href*="pulse.css"]')?.href ??
      document.querySelector('link[href*="activity.css"]')?.href;
    const mod = await import(new URL("./pulse-timeline-chart.js", pulseCssHref).href);
    const pane = document.getElementById("preview-pane");
    const commits = Array.from({ length: 200 }, (_, i) => ({
      oid: (i + 1).toString(16).padStart(40, "0"),
      authored_at: 1796000000 + i * 3600,
      committed_at: 1796000000 + i * 3600,
      subject: \`feat: dense commit (#\${i + 1})\`,
      pr_number: i + 1,
      author_name: "Alice Work",
      contributor_id: "git:aaaaaaaaaaaa",
      is_bot: false,
      additions: 12 + (i % 40),
      deletions: 4 + (i % 15),
      files_changed: 1,
      is_merge: false,
      parent_count: 1,
      merge_parent_oid: null,
    }));
    const model = mod.describeCommitBarsChart(
      { available: true, cap: 200, total_commits: 200, commits },
      null,
      { windowKey: "30d", allowPrLinks: true },
    );
    const measureAt = (widthPx) => {
      const host = document.createElement("div");
      host.style.width = \`\${widthPx}px\`;
      host.style.boxSizing = "border-box";
      const chart = mod.renderStackedCommitChart(document, model, { compact: false });
      host.append(chart);
      pane.append(host);
      const track = chart.querySelector(".pulse-commit-brackets-pr");
      const trackRect = track.getBoundingClientRect();
      const brackets = [...track.querySelectorAll(".pulse-commit-bracket--pr")];
      let minHeight = Infinity;
      let maxRightOverflow = 0;
      for (const b of brackets) {
        const r = b.getBoundingClientRect();
        if (r.height < minHeight) minHeight = r.height;
        const rightDiff = r.right - trackRect.right;
        if (rightDiff > maxRightOverflow) maxRightOverflow = rightDiff;
      }
      const res = {
        widthPx,
        bracketCount: brackets.length,
        trackOverflowPx: track.scrollWidth - track.clientWidth,
        hostOverflowPx: host.scrollWidth - host.clientWidth,
        paneOverflowPx: pane.scrollWidth - pane.clientWidth,
        minHeight: Number(minHeight.toFixed(2)),
        maxRightOverflow: Number(maxRightOverflow.toFixed(2)),
      };
      host.remove();
      return res;
    };
    return { wide800: measureAt(800), narrow500: measureAt(500) };
  })()`);
  for (const probe of [dense200Layout.wide800, dense200Layout.narrow500]) {
    assert.equal(probe.bracketCount, 200, `expected 200 PR brackets at ${probe.widthPx}px`);
    assert.ok(
      probe.trackOverflowPx <= 0,
      `n=200 brackets overflowed track at ${probe.widthPx}px: ${JSON.stringify(probe)}`,
    );
    assert.ok(
      probe.hostOverflowPx <= 0 && probe.paneOverflowPx <= 1,
      `n=200 brackets overflowed host/pane at ${probe.widthPx}px: ${JSON.stringify(probe)}`,
    );
    assert.ok(
      probe.maxRightOverflow <= 0.5,
      `n=200 bracket escaped track right edge at ${probe.widthPx}px: ${JSON.stringify(probe)}`,
    );
    assert.ok(
      probe.minHeight >= 8,
      `n=200 micro bracket height collapsed below 8px at ${probe.widthPx}px: ${JSON.stringify(probe)}`,
    );
  }
  report.dense200Layout = dense200Layout;

  report.githubLight = {
    counterpartHref: light.counterpartHref,
    kpiCount: light.kpiCount,
    cadenceSlots: light.cadenceSlots,
    weekdayCols: light.weekdayCols,
    releaseTags: light.releaseTags,
    branchNames: light.branchNames,
    tagNames: light.tagNames,
    branchPrLines: light.branchPrLines,
    refsLayout: light.refsLayout,
    sectionHeadings: light.sectionHeadings.slice(0, 4),
    feedRowCount: light.feedRowCount,
    nestedScrollboxes: light.nestedScrollboxes,
    paneOverflowPx: light.paneOverflowPx,
  };

  // Band 2: Click inline "Show all" -> expands all 7 cached releases from `/api/plugin/github/releases`!
  await reach(
    "interact",
    `document.querySelectorAll(".folder-activity-release-item").length === 5 && document.querySelector(".folder-activity-releases-show-all") !== null`,
  );
  const releasesBeforeShowAll = await d.evaluate(
    `document.querySelectorAll(".folder-activity-release-item").length`,
  );
  assert.equal(releasesBeforeShowAll, 5, "expected 5 preview releases before Show all");
  await d.evaluate(`document.querySelector(".folder-activity-releases-show-all").click()`);
  await reach(
    "interact",
    `document.querySelectorAll(".folder-activity-release-item").length === 7`,
  );
  const releasesAfterShowAll = await d.evaluate(
    `document.querySelectorAll(".folder-activity-release-item").length`,
  );
  assert.equal(releasesAfterShowAll, 7, "Show all must display all 7 cached GitHub releases");

  // Band 3: Clicking a standalone `mb.refChip(..., { menu: "inline" })` opens `.git-ref-menu`!
  // Review A (A2): verify chip payloads pass bare branch/tag names (never `refs/heads/...` or `refs/tags/...`).
  const refChipMeta = await d.evaluate(`(() => ({
    branches: [...document.querySelectorAll(".folder-activity-branches-list button.git-ref[data-ref-menu]")].map(
      (el) => JSON.parse(el.getAttribute("data-ref-menu") || "{}"),
    ),
    tags: [...document.querySelectorAll(".folder-activity-tags-list button.git-ref.git-ref-tag[data-ref-menu]")].map(
      (el) => JSON.parse(el.getAttribute("data-ref-menu") || "{}"),
    ),
  }))()`);
  assert.ok(
    refChipMeta.branches.length >= 2,
    `expected >= 2 branch chips: ${JSON.stringify(refChipMeta.branches)}`,
  );
  for (const br of refChipMeta.branches) {
    assert.ok(
      !String(br.name).startsWith("refs/"),
      `branch refChip.name must be bare: ${JSON.stringify(br)}`,
    );
    assert.equal(br.name, br.label, `branch refChip.name must match label: ${JSON.stringify(br)}`);
    assert.ok(
      String(br.ref).endsWith(`/${br.name}`),
      `branch refChip.ref must end with /name: ${JSON.stringify(br)}`,
    );
  }
  assert.ok(
    refChipMeta.tags.length >= 1,
    `expected >= 1 tag chip: ${JSON.stringify(refChipMeta.tags)}`,
  );
  for (const tag of refChipMeta.tags) {
    assert.ok(
      !String(tag.name).startsWith("refs/"),
      `tag refChip.name must be bare: ${JSON.stringify(tag)}`,
    );
    assert.equal(tag.name, tag.label, `tag refChip.name must match label: ${JSON.stringify(tag)}`);
    assert.equal(
      tag.ref,
      `refs/tags/${tag.name}`,
      `tag refChip.ref must be refs/tags/<name>: ${JSON.stringify(tag)}`,
    );
  }

  await d.evaluate(
    `document.querySelector(".folder-activity-branches-list button.git-ref[data-ref-menu]").click()`,
  );
  await reach("interact", `Boolean(document.querySelector(".git-ref-menu"))`);
  const refMenuInfo = await d.evaluate(`(() => ({
    labels: [...document.querySelectorAll(".git-ref-menu .menu-item")].map((el) => el.textContent?.trim() ?? ""),
    hrefs: [...document.querySelectorAll(".git-ref-menu a.menu-item[href]")].map((el) => el.getAttribute("href") ?? ""),
  }))()`);
  const refMenuLabels = refMenuInfo.labels;
  assert.ok(
    refMenuLabels.some((t) => t.includes("Copy Branch Name")),
    `inline ref menu missing Copy Branch Name: ${JSON.stringify(refMenuLabels)}`,
  );
  assert.ok(
    refMenuLabels.some((t) => t.includes("View This Branch")),
    `inline ref menu missing View This Branch: ${JSON.stringify(refMenuLabels)}`,
  );
  for (const href of refMenuInfo.hrefs) {
    assert.ok(
      !href.includes("refs/heads/refs/heads/") && !href.includes("refs/tags/refs/tags/"),
      `Open on GitHub URL must not double ref prefix: ${href}`,
    );
  }
  // Dismiss ref menu cleanly.
  await d.evaluate(
    `document.querySelector(".folder-activity-branches-list button.git-ref[data-ref-menu]").click()`,
  );
  await reach("interact", `!document.querySelector(".git-ref-menu")`);

  // Band 2: Expand inert KPress release notes on v1.2.0 & toggle Releases collapse/expand.
  await d.evaluate(`document.querySelector(".folder-activity-release-notes-toggle").click()`);
  await reach(
    "interact",
    `Boolean(document.querySelector(".folder-activity-release-notes article.kpress-inert"))`,
  );
  const releaseNotesText = await d.evaluate(
    `document.querySelector(".folder-activity-release-notes article.kpress-inert")?.textContent?.replace(/\\s+/g, " ").trim() ?? ""`,
  );
  assert.ok(
    releaseNotesText.includes("Activity tab"),
    `expected KPress release notes prose, got: ${releaseNotesText}`,
  );
  // Collapse and re-expand Releases section toggle.
  await d.evaluate(
    `document.querySelector(".folder-activity-releases .folder-activity-section-toggle").click()`,
  );
  await d.frames(1);
  const releasesCollapsed = await d.evaluate(
    `document.querySelector(".folder-activity-releases .folder-activity-section-body")?.hidden === true`,
  );
  assert.equal(releasesCollapsed, true, "Releases section must collapse on toggle click");
  await d.evaluate(
    `document.querySelector(".folder-activity-releases .folder-activity-section-toggle").click()`,
  );
  await d.frames(1);

  // Band 3: Expand clumped UpdateRow inline via `/api/updates/item` -> child commit summaries appear!
  await d.evaluate(`(() => {
    const btn = [...document.querySelectorAll(".mb-object-disclosure")].find(
      (b) => !b.hidden && getComputedStyle(b).display !== "none",
    );
    btn.click();
  })()`);
  await reach("interact", `document.querySelectorAll(".folder-activity-child-title").length >= 2`);
  const clumpedChildCount = await d.evaluate(
    `document.querySelectorAll(".folder-activity-child-title").length`,
  );
  assert.ok(
    clumpedChildCount >= 2,
    `expected >= 2 clumped child summaries, got ${clumpedChildCount}`,
  );

  // Band 3: Click `Load more` -> appends page 2 rows!
  const beforeLoadMore = await d.evaluate(`document.querySelectorAll(".mb-object-item").length`);
  await d.evaluate(`document.querySelector(".folder-activity-load-more").click()`);
  await reach(
    "interact",
    `document.querySelectorAll(".mb-object-item").length > ${beforeLoadMore}`,
  );
  const afterLoadMore = await d.evaluate(`document.querySelectorAll(".mb-object-item").length`);
  assert.ok(
    afterLoadMore > beforeLoadMore,
    `Load more did not append rows (${beforeLoadMore} -> ${afterLoadMore})`,
  );

  // Band 1: Switch Commit Cadence to `By period` -> click a non-zero cadence histogram bar -> narrows Band 4 & shows clearable chip; clear restores & switch back to `Per commit`!
  await d.evaluate(
    `document.querySelector('.folder-activity-chart-controls [data-chip-value="cadence"]').click()`,
  );
  await reach(
    "interact",
    `document.querySelectorAll(".folder-activity-cadence-slot .folder-activity-bar-active").length > 0`,
  );
  const periodCaption = await d.evaluate(
    `document.querySelector(".folder-activity-cadence-caption")?.textContent?.trim() ?? null`,
  );
  assert.ok(
    periodCaption?.startsWith("Commits per "),
    `expected explicit By period caption after toggling mode, got: ${periodCaption}`,
  );
  await d.evaluate(`(() => {
    const slot = [...document.querySelectorAll(".folder-activity-cadence-slot")].find((s) =>
      s.querySelector(".folder-activity-bar-active"),
    );
    slot.click();
  })()`);
  await reach(
    "interact",
    `Boolean(document.querySelector(".folder-activity-bucket-chip")) && document.querySelectorAll(".mb-object-item").length < ${afterLoadMore}`,
  );
  const narrowedCount = await d.evaluate(`document.querySelectorAll(".mb-object-item").length`);
  assert.ok(
    narrowedCount < afterLoadMore,
    `cadence click did not narrow feed (${narrowedCount} vs ${afterLoadMore})`,
  );
  await d.evaluate(`document.querySelector(".folder-activity-bucket-chip").click()`);
  await reach("interact", `!document.querySelector(".folder-activity-bucket-chip")`);
  await d.evaluate(
    `document.querySelector('.folder-activity-chart-controls [data-chip-value="commits"]').click()`,
  );
  await reach("interact", `document.querySelectorAll(".pulse-commit-bar-slot").length > 0`);

  // Shell Refresh (`1`): preserves decoded avatar `<img>` identity!
  await d.evaluate(`(() => {
    window.__actRelImgBefore = document.querySelector(".folder-activity-releases img");
    window.__actFeedImgBefore = document.querySelector(".mb-object-item img");
    window.__actAvatarBefore = window.__actRelImgBefore ?? window.__actFeedImgBefore;
  })()`);
  const updatesCallsBefore = recordedUrls.filter((u) => u.includes("/api/updates")).length;
  await press("1");
  await reach(
    "interact",
    `(() => {
      const btn = document.getElementById("nav-refresh");
      return Boolean(btn && !btn.dataset.refreshing && btn.getAttribute("aria-disabled") !== "true");
    })()`,
  );
  await d.frames(2);
  const updatesCallsAfter = recordedUrls.filter((u) => u.includes("/api/updates")).length;
  assert.ok(
    updatesCallsAfter > updatesCallsBefore,
    `expected shell Refresh (1) to re-fetch /api/updates (${updatesCallsBefore} -> ${updatesCallsAfter})`,
  );
  const avatarDiag = await d.evaluate(`(() => {
    const relImg = document.querySelector(".folder-activity-releases img");
    const feedImg = document.querySelector(".mb-object-item img");
    const cur = relImg ?? feedImg;
    return {
      hasBefore: Boolean(window.__actAvatarBefore),
      beforeSrc: window.__actAvatarBefore?.getAttribute("src") ?? null,
      curSrc: cur?.getAttribute("src") ?? null,
      sameNode: Boolean(window.__actAvatarBefore && cur === window.__actAvatarBefore),
      complete: Boolean(cur && cur.complete),
      naturalWidth: cur ? cur.naturalWidth : -1,
      relCount: document.querySelectorAll(".folder-activity-releases img").length,
      feedCount: document.querySelectorAll(".mb-object-item img").length,
      feedSameNode: Boolean(window.__actFeedImgBefore && feedImg === window.__actFeedImgBefore),
      feedComplete: Boolean(feedImg && feedImg.complete && feedImg.naturalWidth > 0),
    };
  })()`);
  const avatarPreserved = Boolean(
    avatarDiag.hasBefore &&
      avatarDiag.sameNode &&
      avatarDiag.complete &&
      avatarDiag.naturalWidth > 0 &&
      avatarDiag.feedSameNode &&
      avatarDiag.feedComplete,
  );
  assert.equal(
    avatarPreserved,
    true,
    `Shell Refresh (1) must preserve decoded avatar <img> DOM node (diag=${JSON.stringify(avatarDiag)})`,
  );
  report.interactions = {
    releaseNotesText,
    clumpedChildCount,
    beforeLoadMore,
    afterLoadMore,
    narrowedCount,
    avatarPreserved,
  };

  // Dark theme & narrow viewport (820px): colors change and zero horizontal overflow.
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "dark" }],
  });
  await d.evaluate(`(() => {
    document.documentElement.classList.remove("theme-anim");
    document.documentElement.setAttribute("data-theme", "dark");
  })()`);
  await d.frames(2);
  const dark = await d.evaluate(MEASURE_ACTIVITY);
  assert.notEqual(dark.colors.bg, light.colors.bg, "dark theme background must differ from light");
  assert.notEqual(dark.colors.text, light.colors.text, "dark theme text must differ from light");
  await resize(820, 900);
  await d.frames(2);
  const narrowDark = await d.evaluate(MEASURE_ACTIVITY);
  assert.ok(
    narrowDark.paneOverflowPx <= 1,
    `narrow dark viewport overflowed by ${narrowDark.paneOverflowPx}px`,
  );
  assert.equal(
    narrowDark.refsLayout?.stacked,
    true,
    `narrow viewport must stack Branches | Tags vertically: ${JSON.stringify(narrowDark.refsLayout)}`,
  );
  for (let i = 1; i < narrowDark.visibleAxisTicks.length; i += 1) {
    assert.ok(
      narrowDark.visibleAxisTicks[i].left >= narrowDark.visibleAxisTicks[i - 1].right - 0.5,
      `Activity narrow axis ticks overlapped: ${JSON.stringify(narrowDark.visibleAxisTicks)}`,
    );
  }
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await d.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
  await resize(1920, 900);
  await d.frames(2);
  report.darkAndNarrow = { darkBg: dark.colors.bg, narrowOverflowPx: narrowDark.paneOverflowPx };

  // Contributors (`C`) -> `View all in Activity` contributor filter handoff!
  await press("c");
  await reach("interact", `Boolean(document.querySelector(".folder-contributors-activity-link"))`);
  await d.evaluate(`document.querySelector(".folder-contributors-activity-link").click()`);
  await reach(
    "interact",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(m && m.actorChip && m.counterpartHref === "https://github.com/octo/demo/pulse");
    })()`,
  );
  const afterContribHandoff = await d.evaluate(MEASURE_ACTIVITY);
  assert.ok(
    afterContribHandoff.actorChip,
    "Contributors -> Activity handoff must activate contributor filter chip",
  );
  report.contributorsHandoff = { actorChip: afterContribHandoff.actorChip };

  // Press `o` back to Overview -> Counterpart restores to default repo view, and clicking sparkline opens Activity!
  await press("o");
  await reach(
    "interact",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      const href = shown?.pane?.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href");
      return Boolean(shown && shown.tab.dataset.tab === "overview" && href === "https://github.com/octo/demo/tree/trunk");
    })()`,
  );
  await d.evaluate(`document.querySelector(".repo-pulse-sparkline").click()`);
  await reach("interact", `Boolean(${MEASURE_ACTIVITY})`);

  async function resetToBlank() {
    await within("nav", budgets.nav, () => navigate("about:blank"));
    await d.waitFor(`location.href === "about:blank"`, 2000);
    await d.frames(2);
  }

  // ── 2. Cold direct `/view/#activity` URL load ──
  await resetToBlank();
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/#activity`));
  await reach(
    "github_direct_hash_ready",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(m && m.counterpartHref === "https://github.com/octo/demo/pulse" && m.feedRowCount > 0);
    })()`,
  );
  report.directHash = { ok: true };

  // ── 3. GitHub repo subfolder (`/view/src/`): NO Activity tab & 0 activity requests ──
  await resetToBlank();
  const subStartIdx = recordedUrls.length;
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/src/`));
  await reach(
    "subfolder_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      return Boolean(shown && shown.tab.dataset.tab === "overview");
    })()`,
  );
  await d.frames(3);
  const subCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const tabs = [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab);
    return { tabs };
  })()`);
  const subUrls = recordedUrls.slice(subStartIdx).filter((u) => u.startsWith(githubBase));
  const subActivityReqs = subUrls.filter(
    (u) =>
      u.includes("activity-view") ||
      u.includes("activity-model") ||
      u.includes("activity.css") ||
      u.includes("/api/updates"),
  );
  assert.ok(
    !subCheck.tabs.includes("activity"),
    `subfolder must not offer Activity tab: ${JSON.stringify(subCheck.tabs)}`,
  );
  assert.equal(
    subActivityReqs.length,
    0,
    `subfolder made activity requests: ${JSON.stringify(subActivityReqs)}`,
  );
  report.subfolder = { tabs: subCheck.tabs, activityRequests: subActivityReqs.length };

  // ── 4. Local-only Git repo: Activity renders offline with Releases hidden, Branches|Tags populated, and 0 GitHub calls ──
  await resetToBlank();
  const localStartIdx = recordedUrls.length;
  await within("nav", budgets.nav, () => navigate(`${localGitBase}/view/#activity`));
  await reach(
    "local_activity_ready",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(
        m &&
          m.releasesHidden === true &&
          m.branchNames.includes("trunk") &&
          m.tagNames.includes("v1.0.0") &&
          m.feedRowCount > 0 &&
          m.weekdayCols === 7,
      );
    })()`,
  );
  const localMeasured = await d.evaluate(MEASURE_ACTIVITY);
  const localUrls = recordedUrls.slice(localStartIdx).filter((u) => u.startsWith(localGitBase));
  const localGhReqs = localUrls.filter((u) => u.includes("/api/plugin/github/"));
  assert.equal(
    localGhReqs.length,
    0,
    `local-only repo issued GitHub calls: ${JSON.stringify(localGhReqs)}`,
  );
  assert.equal(
    localMeasured.noticeCount,
    0,
    `local-only repo showed notices: ${localMeasured.noticeCount}`,
  );
  assert.equal(
    localMeasured.releasesHidden,
    true,
    "local-only repo must NEVER let plain Git tags impersonate GitHub releases",
  );
  assert.ok(
    localMeasured.tagNames.includes("v1.0.0"),
    "local-only repo must render v1.0.0 inside Band 3 Tags column",
  );
  report.localOnly = {
    releasesHidden: localMeasured.releasesHidden,
    branchNames: localMeasured.branchNames,
    tagNames: localMeasured.tagNames,
    feedRowCount: localMeasured.feedRowCount,
    githubCalls: localGhReqs.length,
    noticeCount: localMeasured.noticeCount,
  };

  // ── 5. Plain folder: NO Activity tab & 0 activity requests ──
  await resetToBlank();
  const plainStartIdx = recordedUrls.length;
  await within("nav", budgets.nav, () => navigate(`${plainFolderBase}/view/`));
  await reach(
    "plain_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      return Boolean(shown && shown.tab.dataset.tab === "overview");
    })()`,
  );
  await d.frames(3);
  const plainCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const tabs = [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab);
    return { tabs };
  })()`);
  const plainUrls = recordedUrls.slice(plainStartIdx).filter((u) => u.startsWith(plainFolderBase));
  const plainActivityReqs = plainUrls.filter(
    (u) =>
      u.includes("activity-view") ||
      u.includes("activity-model") ||
      u.includes("activity.css") ||
      u.includes("/api/updates"),
  );
  assert.ok(
    !plainCheck.tabs.includes("activity"),
    `plain folder must not offer Activity tab: ${JSON.stringify(plainCheck.tabs)}`,
  );
  assert.equal(
    plainActivityReqs.length,
    0,
    `plain folder made activity requests: ${JSON.stringify(plainActivityReqs)}`,
  );
  report.plainFolder = { tabs: plainCheck.tabs, activityRequests: plainActivityReqs.length };

  assert.equal(
    browser.exceptions.length,
    0,
    `browser JS exceptions: ${JSON.stringify(browser.exceptions)}`,
  );
} catch (err) {
  failure = err;
} finally {
  await within("closed", budgets.closed, () => browser.close()).catch((err) => {
    failure ??= err;
  });
}

if (failure) {
  process.stderr.write(`${failure.stack || failure}\n`);
  process.exit(1);
}
process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
