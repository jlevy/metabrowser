// `Pulse` (`L`) root folder view (Bands 1–3: Pulse Summary, Standalone Releases,
// Two-Column Branches and Tags), `.view-header` release chip handoff, Overview deep links,
// GitHub `/pulse` counterpart routing, and offline/isolation guarantees verified in headless
// Chrome against live `metab` servers (GitHub checkout + subfolder, local-only Git repo,
// plain folder).
//
//   node tests/dom/pulse-chrome.mjs <profile dir> <plan json>
import assert from "node:assert/strict";
import path from "node:path";

const HERE = import.meta.dirname;
const { launchBrowser, driver } = await import(
  path.resolve(HERE, "../../explorations/performance-loop/transitions-recorder.mjs")
);

const [profileDir, planJson] = process.argv.slice(2);
if (!profileDir || !planJson) {
  throw new Error("usage: pulse-chrome.mjs <profile dir> <plan json>");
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
  const host = pane.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') ?? pane;
  const tab = host.querySelector(":scope > .tab-bar > .tab-btn.active");
  const view = host.querySelector(':scope > [data-active-view="true"]');
  return tab && view && tab.dataset.tab === view.dataset.tabContent ? { pane: host, tab, view } : null;
})()`;

const MEASURE_PULSE = `(() => {
  const shown = ${COMMITTED_VIEW};
  if (!shown || shown.tab.dataset.tab !== "pulse") {
    return null;
  }
  const { pane, view } = shown;
  const counterpartHref =
    pane.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href") ?? null;
  const kpiCards = [...view.querySelectorAll(".folder-pulse-kpi")].map((el) =>
    el.textContent?.replace(/\\s+/g, " ").trim() ?? "",
  );
  const cadenceSlots = view.querySelectorAll(".folder-pulse-cadence-slot").length;
  const stackedCommitBars = view.querySelectorAll(".pulse-commit-bar-slot").length;
  const stackedAddSegs = view.querySelectorAll(".pulse-commit-seg-add").length;
  const stackedDelSegs = view.querySelectorAll(".pulse-commit-seg-del").length;
  const prBrackets = [...view.querySelectorAll(".pulse-commit-bracket--pr")].map((el) => ({
    href: el.getAttribute("href"),
    text: el.textContent?.trim() ?? "",
    tip: el.getAttribute("data-tip-text") ?? "",
  }));
  const timelineMode =
    view.querySelector(".folder-pulse-timeline")?.getAttribute("data-timeline-mode") ?? null;
  const cadenceCaption =
    view.querySelector(".folder-pulse-cadence-caption")?.textContent?.trim() ?? null;
  const weekdayCaption =
    view.querySelector(".folder-pulse-weekday-caption")?.textContent?.trim() ?? null;
  const visibleAxisTicks = [
    ...view.querySelectorAll(".folder-pulse-axis-labels .pulse-timeline-tick"),
  ]
    .filter((el) => getComputedStyle(el).display !== "none")
    .map((el) => {
      const r = el.getBoundingClientRect();
      return { text: el.textContent?.trim() ?? "", left: r.left, right: r.right };
    });
  const weekdayCols = view.querySelectorAll(".folder-pulse-weekday-col").length;
  const firstCadenceBar =
    view.querySelector(".pulse-commit-seg-add") ??
    view.querySelector(".folder-pulse-cadence-slot .folder-pulse-bar-active");
  const releaseTags = [
    ...view.querySelectorAll(".folder-pulse-releases button.git-ref.git-ref-tag[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const branchNames = [
    ...view.querySelectorAll(".folder-pulse-branches-list button.git-ref[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const tagNames = [
    ...view.querySelectorAll(".folder-pulse-tags-list button.git-ref.git-ref-tag[data-ref-menu]"),
  ].map((el) => el.textContent?.trim() ?? "");
  const branchPrLines = [...view.querySelectorAll(".folder-pulse-ref-pull")].map((el) => ({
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
  const toolbarHasRefresh = [...view.querySelectorAll(".folder-pulse-toolbar button")].some(
    (b) => (b.textContent?.trim().toLowerCase() ?? "") === "refresh",
  );
  const releasesToggle = view.querySelector(".folder-pulse-releases .folder-pulse-section-toggle");
  const releasesToggleStyle = releasesToggle ? getComputedStyle(releasesToggle) : null;
  const releasesSec = view.querySelector(".folder-pulse-releases");
  const refsSec = view.querySelector(".folder-pulse-refs");
  const noticeCount = view.querySelectorAll(".notice").length;
  const pulseTabSheetLoaded = Boolean(document.querySelector('link[href*="pulse-tab.css"]'));
  return {
    theme: document.documentElement.getAttribute("data-theme") || "light",
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    pulseTabSheetLoaded,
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
    releasesShowAllVisible: Boolean(view.querySelector(".folder-pulse-releases-show-all")),
    branchNames,
    tagNames,
    branchPrLines,
    adHocPinBtnCount,
    refsDataSection: refsSec?.getAttribute("data-section") ?? null,
    refsLayout,
    toolbarHasRefresh,
    noticeCount,
    releasesDataSection: releasesSec?.getAttribute("data-section") ?? null,
    releasesStaticIdCount: document.querySelectorAll("#pulse-releases").length,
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
          activeTab: document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active')?.dataset.tab ?? null,
          tabs: [...document.querySelectorAll('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn')].map((b) => b.dataset.tab),
          counterpart: document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .counterpart-open')?.getAttribute("href") ?? null,
          releases: [...document.querySelectorAll(".folder-pulse-releases button.git-ref")].map((e) => e.textContent),
          tags: [...document.querySelectorAll(".folder-pulse-tags-list button.git-ref")].map((e) => e.textContent),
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
  await cdp.send("Page.enable");
  await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
    source: `(() => {
      window.__recreatedLoading = 0;
      const lastBySlot = new WeakMap();
      const SLOT_SEL = ".folder-activity-state-slot, .folder-pulse-state-slot, .folder-contributors-state-slot, .repo-pulse-history, .repo-recent-activity-status";
      const observer = new MutationObserver((mutations) => {
        for (const m of mutations) {
          if (!(m.target instanceof Element) || !m.target.matches(SLOT_SEL)) continue;
          const addedLoading = [...m.addedNodes].filter(
            (n) => n instanceof Element && n.classList.contains("mb-delayed-loading"),
          );
          if (addedLoading.length > 0) {
            const prev = lastBySlot.get(m.target);
            for (const el of addedLoading) {
              if (prev && prev !== el) {
                window.__recreatedLoading += 1;
              }
              lastBySlot.set(m.target, el);
            }
          } else if (m.addedNodes.length > 0) {
            lastBySlot.delete(m.target);
          }
        }
      });
      observer.observe(document, { childList: true, subtree: true });
    })();`,
  });
  await cdp.send("Network.enable");
  const recordedUrls = [];
  cdp.on("Network.requestWillBeSent", (params) => {
    if (params?.request?.url) {
      recordedUrls.push(params.request.url);
    }
  });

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

  // ── 1. GitHub checkout root Overview -> Overview rail release link -> Pulse tab ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/`));
  await reach(
    "github_overview_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      if (!shown || shown.tab.dataset.tab !== "overview") return false;
      const spark = shown.view.querySelector(".repo-pulse-sparkline");
      const overviewReleasesCount = shown.view.querySelector(".repo-pulse-count-releases");
      const overviewRailRelease = shown.view.querySelector(".repo-pulse-rail-release-link");
      return Boolean(spark && overviewReleasesCount && overviewRailRelease);
    })()`,
  );

  const overviewCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const tabs = [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab);
    return {
      tabs,
      fullPulseHref: shown.view.querySelector(".repo-pulse-full-pulse")?.getAttribute("href"),
      headerReleaseHref: shown.pane.querySelector(':scope > .view-header a[href="/view/#pulse-releases"]')?.getAttribute("href") ?? null,
      overviewReleasesCountHref: shown.view.querySelector(".repo-pulse-count-releases")?.getAttribute("href"),
      overviewRailReleaseHref: shown.view.querySelector(".repo-pulse-rail-release-link")?.getAttribute("href"),
    };
  })()`);
  assert.deepEqual(
    overviewCheck.tabs.slice(0, 5),
    ["overview", "pulse", "activity", "contributors", "treemap"],
    `expected tab order Overview · Pulse · Activity · Contributors · Treemap, got ${JSON.stringify(overviewCheck.tabs)}`,
  );
  assert.equal(overviewCheck.fullPulseHref, "/view/#pulse");
  assert.equal(overviewCheck.headerReleaseHref, null);
  assert.equal(overviewCheck.overviewReleasesCountHref, "/view/#pulse-releases");
  assert.equal(overviewCheck.overviewRailReleaseHref, "/view/#pulse-releases");
  report.overview = overviewCheck;

  // Click Overview rail release link -> opens Pulse at `#pulse-releases`.
  await d.evaluate(`document.querySelector(".repo-pulse-rail-release-link").click()`);
  await reach(
    "github_pulse_ready",
    `(() => {
      const m = ${MEASURE_PULSE};
      return Boolean(
        m &&
          m.counterpartHref === "https://github.com/octo/demo/pulse" &&
          m.releaseTags.includes("v1.2.0") &&
          m.releaseTags.length === 5 &&
          m.releasesShowAllVisible &&
          m.branchNames.includes("trunk") &&
          m.tagNames.includes("v1.0.0") &&
          m.branchPrLines.some((c) => c.href === "/pull/42") &&
          m.weekdayCols === 7 &&
          m.stackedCommitBars > 0 &&
          m.prBrackets.some((b) => b.href === "/pull/41"),
      );
    })()`,
  );

  const light = await d.evaluate(MEASURE_PULSE);
  assert.equal(light.toolbarHasRefresh, false, "Pulse toolbar must not render a Refresh button");
  assert.equal(
    light.adHocPinBtnCount,
    0,
    "Pulse must never render ad-hoc 'View branch' or 'View tag' buttons",
  );
  assert.equal(light.releasesDataSection, "pulse-releases");
  assert.equal(light.refsDataSection, "pulse-refs");
  assert.equal(
    light.refsLayout?.sideBySide,
    true,
    `Wide viewport must render Branches | Tags side by side: ${JSON.stringify(light.refsLayout)}`,
  );
  assert.equal(light.pulseTabSheetLoaded, true, "Pulse tab must load pulse-tab.css on demand");
  assert.equal(light.releasesStaticIdCount, 0, "Pulse must not emit duplicate #pulse-releases id");
  assert.ok(light.releasesToggleControls, "Releases section toggle must declare aria-controls");
  assert.equal(light.releasesToggleBg, "rgba(0, 0, 0, 0)");
  assert.equal(light.releasesToggleBorderWidth, "0px");
  assert.equal(light.noticeCount, 0);
  assert.ok(light.paneOverflowPx <= 1, `wide viewport overflowed by ${light.paneOverflowPx}px`);
  assert.equal(light.weekdayCols, 7);
  assert.equal(light.timelineMode, "commits");
  assert.ok(light.stackedCommitBars > 0 && light.stackedAddSegs > 0 && light.stackedDelSegs > 0);
  assert.ok(light.prBrackets.some((b) => b.href === "/pull/41"));
  assert.ok(light.cadenceCaption?.includes("commits · additions / deletions / merges"));
  assert.ok(light.weekdayCaption?.startsWith("Commits by weekday"));
  assert.ok(light.visibleAxisTicks.length >= 3);
  for (let i = 1; i < light.visibleAxisTicks.length; i += 1) {
    assert.ok(
      light.visibleAxisTicks[i].left >= light.visibleAxisTicks[i - 1].right - 0.5,
      `Pulse wide axis ticks overlapped: ${JSON.stringify(light.visibleAxisTicks)}`,
    );
  }

  // Dense `n = 200` single-commit PR brackets across 800px and 500px hosts: zero overflow & >= 8px height.
  const dense200Layout = await d.evaluate(`(async () => {
    const pulseCssHref = document.querySelector('link[href*="pulse.css"]')?.href;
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
    assert.equal(probe.bracketCount, 200);
    assert.ok(probe.trackOverflowPx <= 0);
    assert.ok(probe.hostOverflowPx <= 0 && probe.paneOverflowPx <= 1);
    assert.ok(probe.maxRightOverflow <= 0.5);
    assert.ok(probe.minHeight >= 8);
  }
  report.dense200Layout = dense200Layout;

  report.githubLight = {
    counterpartHref: light.counterpartHref,
    kpiCount: light.kpiCount,
    stackedCommitBars: light.stackedCommitBars,
    weekdayCols: light.weekdayCols,
    releaseTags: light.releaseTags,
    branchNames: light.branchNames,
    tagNames: light.tagNames,
    branchPrLines: light.branchPrLines,
    refsLayout: light.refsLayout,
    paneOverflowPx: light.paneOverflowPx,
  };

  // Band 2: Click inline "Show all" -> expands all 7 cached releases!
  await d.evaluate(`document.querySelector(".folder-pulse-releases-show-all").click()`);
  await reach("interact", `document.querySelectorAll(".folder-pulse-release-item").length === 7`);
  const releasesAfterShowAll = await d.evaluate(
    `document.querySelectorAll(".folder-pulse-release-item").length`,
  );
  assert.equal(releasesAfterShowAll, 7);

  // Band 3: Standalone `mb.refChip(..., { menu: "inline" })` payloads & dropdown menu!
  const refChipMeta = await d.evaluate(`(() => ({
    branches: [...document.querySelectorAll(".folder-pulse-branches-list button.git-ref[data-ref-menu]")].map(
      (el) => JSON.parse(el.getAttribute("data-ref-menu") || "{}"),
    ),
    tags: [...document.querySelectorAll(".folder-pulse-tags-list button.git-ref.git-ref-tag[data-ref-menu]")].map(
      (el) => JSON.parse(el.getAttribute("data-ref-menu") || "{}"),
    ),
  }))()`);
  assert.ok(refChipMeta.branches.length >= 2);
  for (const br of refChipMeta.branches) {
    assert.ok(!String(br.name).startsWith("refs/"));
    assert.equal(br.name, br.label);
    assert.ok(String(br.ref).endsWith(`/${br.name}`));
  }
  assert.ok(refChipMeta.tags.length >= 1);
  for (const tag of refChipMeta.tags) {
    assert.ok(!String(tag.name).startsWith("refs/"));
    assert.equal(tag.name, tag.label);
    assert.equal(tag.ref, `refs/tags/${tag.name}`);
  }

  await d.evaluate(
    `document.querySelector(".folder-pulse-branches-list button.git-ref[data-ref-menu]").click()`,
  );
  await reach("interact", `Boolean(document.querySelector(".git-ref-menu"))`);
  const refMenuInfo = await d.evaluate(`(() => ({
    labels: [...document.querySelectorAll(".git-ref-menu .menu-item")].map((el) => el.textContent?.trim() ?? ""),
    hrefs: [...document.querySelectorAll(".git-ref-menu a.menu-item[href]")].map((el) => el.getAttribute("href") ?? ""),
  }))()`);
  assert.ok(refMenuInfo.labels.some((t) => t.includes("Copy Branch Name")));
  assert.ok(refMenuInfo.labels.some((t) => t.includes("View This Branch")));
  for (const href of refMenuInfo.hrefs) {
    assert.ok(!href.includes("refs/heads/refs/heads/") && !href.includes("refs/tags/refs/tags/"));
  }
  await d.evaluate(
    `document.querySelector(".folder-pulse-branches-list button.git-ref[data-ref-menu]").click()`,
  );
  await reach("interact", `!document.querySelector(".git-ref-menu")`);

  // Band 2: Expand inert KPress release notes on v1.2.0 & toggle Releases collapse/expand.
  await d.evaluate(`document.querySelector(".folder-pulse-release-notes-toggle").click()`);
  await reach(
    "interact",
    `Boolean(document.querySelector(".folder-pulse-release-notes article.kpress-inert"))`,
  );
  const releaseNotesText = await d.evaluate(
    `document.querySelector(".folder-pulse-release-notes article.kpress-inert")?.textContent?.replace(/\\s+/g, " ").trim() ?? ""`,
  );
  assert.ok(releaseNotesText.includes("Pulse tab"));
  const releaseNotesTypography = await d.evaluate(`(() => {
    const host = document.querySelector(".folder-pulse-release-notes");
    const prose = host?.querySelector(".kpress-prose");
    const item = prose?.querySelector("li, p");
    const h2 = prose?.querySelector("h2");
    const probe = document.createElement("span");
    probe.style.fontFamily = "var(--prose-sans-font)";
    document.body.append(probe);
    const expectedSans = getComputedStyle(probe).fontFamily;
    probe.remove();
    const kpressDocumentLink = document.querySelector('link[data-kpress-asset][href*="document.css"]');
    return {
      proseFont: document.documentElement.dataset.proseFont ?? null,
      hasKpressDocumentCss: Boolean(kpressDocumentLink?.sheet),
      hasChromeProse: host?.classList.contains("chrome-prose") ?? false,
      expectedSans,
      itemFamily: item ? getComputedStyle(item).fontFamily : null,
      h2Family: h2 ? getComputedStyle(h2).fontFamily : null,
      h2Style: h2 ? getComputedStyle(h2).fontStyle : null,
    };
  })()`);
  assert.equal(releaseNotesTypography.proseFont, "serif");
  assert.equal(releaseNotesTypography.hasKpressDocumentCss, true);
  assert.equal(releaseNotesTypography.hasChromeProse, true);
  assert.equal(releaseNotesTypography.itemFamily, releaseNotesTypography.expectedSans);
  assert.equal(releaseNotesTypography.h2Family, releaseNotesTypography.expectedSans);
  assert.equal(releaseNotesTypography.h2Style, "normal");
  await d.evaluate(
    `document.querySelector(".folder-pulse-releases .folder-pulse-section-toggle").click()`,
  );
  await d.frames(1);
  assert.equal(
    await d.evaluate(
      `document.querySelector(".folder-pulse-releases .folder-pulse-section-body")?.hidden === true`,
    ),
    true,
  );
  await d.evaluate(
    `document.querySelector(".folder-pulse-releases .folder-pulse-section-toggle").click()`,
  );
  await d.frames(1);

  // Band 1: Switch Commit Cadence to `By period` and back to `Per commit`.
  await d.evaluate(
    `document.querySelector('.folder-pulse-chart-controls [data-chip-value="cadence"]').click()`,
  );
  await reach(
    "interact",
    `document.querySelectorAll(".folder-pulse-cadence-slot .folder-pulse-bar-active").length > 0`,
  );
  const periodCaption = await d.evaluate(
    `document.querySelector(".folder-pulse-cadence-caption")?.textContent?.trim() ?? null`,
  );
  assert.ok(periodCaption?.startsWith("Commits per "));
  await d.evaluate(
    `document.querySelector('.folder-pulse-chart-controls [data-chip-value="commits"]').click()`,
  );
  await reach("interact", `document.querySelectorAll(".pulse-commit-bar-slot").length > 0`);

  // Shell Refresh (via `#nav-refresh` inside Cloud Status popover): preserves decoded release avatar `<img>` identity!
  await d.evaluate(`(() => {
    window.__pulseRelImgBefore = document.querySelector(".folder-pulse-releases img");
  })()`);
  const pulseCallsBefore = recordedUrls.filter((u) => u.includes("/api/git/pulse?")).length;
  await d.evaluate(`document.getElementById("nav-refresh")?.click()`);
  await reach(
    "interact",
    `(() => {
      const btn = document.getElementById("nav-refresh");
      return Boolean(btn && !btn.dataset.refreshing && btn.getAttribute("aria-disabled") !== "true");
    })()`,
  );
  await d.frames(2);
  const pulseCallsAfter = recordedUrls.filter((u) => u.includes("/api/git/pulse?")).length;
  assert.ok(
    pulseCallsAfter > pulseCallsBefore,
    `expected shell Refresh (1) to re-fetch /api/git/pulse (${pulseCallsBefore} -> ${pulseCallsAfter})`,
  );
  const avatarDiag = await d.evaluate(`(() => {
    const cur = document.querySelector(".folder-pulse-releases img");
    return {
      hasBefore: Boolean(window.__pulseRelImgBefore),
      sameNode: Boolean(window.__pulseRelImgBefore && cur === window.__pulseRelImgBefore),
      complete: Boolean(cur && cur.complete),
      naturalWidth: cur ? cur.naturalWidth : -1,
    };
  })()`);
  const avatarPreserved = Boolean(
    avatarDiag.hasBefore &&
      avatarDiag.sameNode &&
      avatarDiag.complete &&
      avatarDiag.naturalWidth > 0,
  );
  assert.equal(
    avatarPreserved,
    true,
    `Shell Refresh (1) must preserve decoded release avatar <img> node (diag=${JSON.stringify(avatarDiag)})`,
  );
  report.interactions = {
    releasesAfterShowAll,
    releaseNotesText,
    periodCaption,
    avatarPreserved,
  };

  // Dark theme & narrow viewport (820px): colors change, zero overflow, Branches|Tags stack vertically.
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "dark" }],
  });
  await d.evaluate(`(() => {
    document.documentElement.classList.remove("theme-anim");
    document.documentElement.setAttribute("data-theme", "dark");
  })()`);
  await d.frames(2);
  const dark = await d.evaluate(MEASURE_PULSE);
  assert.notEqual(dark.colors.bg, light.colors.bg);
  assert.notEqual(dark.colors.text, light.colors.text);
  await resize(820, 900);
  await d.frames(2);
  const narrowDark = await d.evaluate(MEASURE_PULSE);
  assert.ok(
    narrowDark.paneOverflowPx <= 1,
    `narrow dark viewport overflowed by ${narrowDark.paneOverflowPx}px`,
  );
  assert.equal(narrowDark.refsLayout?.stacked, true);
  for (let i = 1; i < narrowDark.visibleAxisTicks.length; i += 1) {
    assert.ok(
      narrowDark.visibleAxisTicks[i].left >= narrowDark.visibleAxisTicks[i - 1].right - 0.5,
      `Pulse narrow axis ticks overlapped: ${JSON.stringify(narrowDark.visibleAxisTicks)}`,
    );
  }
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await d.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
  await resize(1920, 900);
  await d.frames(2);
  report.darkAndNarrow = { darkBg: dark.colors.bg, narrowOverflowPx: narrowDark.paneOverflowPx };

  // Press `o` back to Overview -> Counterpart restores, clicking Branches KPI opens `#pulse-refs` on Pulse!
  await press("o");
  await reach(
    "interact",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      const href = shown?.pane?.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href");
      return Boolean(shown && shown.tab.dataset.tab === "overview" && href === "https://github.com/octo/demo/tree/trunk");
    })()`,
  );
  await d.evaluate(`document.querySelector('a[href="/view/#pulse-refs"]').click()`);
  await reach("interact", `Boolean(${MEASURE_PULSE})`);

  async function resetToBlank() {
    await within("nav", budgets.nav, () => navigate("about:blank"));
    await d.waitFor(`location.href === "about:blank"`, 2000);
    await d.frames(2);
  }

  // ── 2. Cold direct `/view/#pulse` URL load ──
  await resetToBlank();
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/#pulse`));
  await reach(
    "github_direct_hash_ready",
    `(() => {
      const m = ${MEASURE_PULSE};
      return Boolean(m && m.counterpartHref === "https://github.com/octo/demo/pulse" && m.kpiCount >= 5);
    })()`,
  );
  const directHashRecreatedLoading = await d.evaluate(`window.__recreatedLoading ?? 0`);
  assert.equal(
    directHashRecreatedLoading,
    0,
    `direct /view/#pulse recreated loading nodes ${directHashRecreatedLoading} time(s)`,
  );
  report.directHash = { ok: true, recreatedLoading: directHashRecreatedLoading };

  // ── 3. GitHub repo subfolder (`/view/src/`): NO Pulse tab & 0 pulse requests ──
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
  const subPulseReqs = subUrls.filter(
    (u) =>
      u.includes("pulse-view") ||
      u.includes("pulse-model") ||
      u.includes("pulse-tab.css") ||
      u.includes("activity.css") ||
      u.includes("contributors.css") ||
      u.includes("/api/git/pulse"),
  );
  assert.ok(
    !subCheck.tabs.includes("pulse"),
    `subfolder offered Pulse tab: ${JSON.stringify(subCheck.tabs)}`,
  );
  assert.equal(
    subPulseReqs.length,
    0,
    `subfolder made pulse requests: ${JSON.stringify(subPulseReqs)}`,
  );
  report.subfolder = { tabs: subCheck.tabs, pulseRequests: subPulseReqs.length };

  // ── 4. Local-only Git repo: Pulse renders offline with Releases hidden, Branches|Tags populated, 0 GitHub calls ──
  await resetToBlank();
  const localStartIdx = recordedUrls.length;
  await within("nav", budgets.nav, () => navigate(`${localGitBase}/view/#pulse`));
  await reach(
    "local_pulse_ready",
    `(() => {
      const m = ${MEASURE_PULSE};
      return Boolean(
        m &&
          m.releasesHidden === true &&
          m.branchNames.includes("trunk") &&
          m.tagNames.includes("v1.0.0") &&
          m.weekdayCols === 7,
      );
    })()`,
  );
  const localMeasured = await d.evaluate(MEASURE_PULSE);
  const localUrls = recordedUrls.slice(localStartIdx).filter((u) => u.startsWith(localGitBase));
  const localGhReqs = localUrls.filter((u) => u.includes("/api/plugin/github/"));
  assert.equal(localGhReqs.length, 0);
  assert.equal(localMeasured.noticeCount, 0);
  assert.equal(localMeasured.releasesHidden, true);
  assert.ok(localMeasured.tagNames.includes("v1.0.0"));
  report.localOnly = {
    releasesHidden: localMeasured.releasesHidden,
    branchNames: localMeasured.branchNames,
    tagNames: localMeasured.tagNames,
    githubCalls: localGhReqs.length,
    noticeCount: localMeasured.noticeCount,
  };

  // ── 5. Plain folder: NO Pulse tab & 0 pulse requests ──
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
  const plainPulseReqs = plainUrls.filter(
    (u) =>
      u.includes("pulse-view") ||
      u.includes("pulse-model") ||
      u.includes("pulse-tab.css") ||
      u.includes("activity.css") ||
      u.includes("contributors.css") ||
      u.includes("/api/git/pulse"),
  );
  assert.ok(!plainCheck.tabs.includes("pulse"));
  assert.equal(plainPulseReqs.length, 0);
  report.plainFolder = { tabs: plainCheck.tabs, pulseRequests: plainPulseReqs.length };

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
