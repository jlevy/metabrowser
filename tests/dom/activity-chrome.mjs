// Streamlined `Activity` (`Y`) root folder view (dedicated chronological Activity Feed
// immediately at the top with zero telemetry bands above it), Overview `All activity`
// handoff, `Contributors` -> `Activity` contributor filter handoff, GitHub `/activity`
// counterpart routing, and offline/isolation guarantees verified in headless Chrome against
// live `metab` servers (GitHub checkout + subfolder, local-only Git repo, plain folder).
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
  const telemetryBandsAboveFeed = view.querySelectorAll(
    ".pulse-kpi-strip, .folder-pulse-summary, .folder-pulse-releases, .folder-pulse-refs, .folder-activity-summary, .folder-activity-releases, .folder-activity-refs",
  ).length;
  const toolbarEl = view.querySelector(".folder-activity-toolbar");
  const feedBand = view.querySelector(".folder-activity-feed");
  const toolbarRect = toolbarEl?.getBoundingClientRect() ?? null;
  const feedRect = feedBand?.getBoundingClientRect() ?? null;
  const gapBelowToolbarPx =
    toolbarRect && feedRect ? Number((feedRect.top - toolbarRect.bottom).toFixed(1)) : null;
  const sectionHeadings = [...view.querySelectorAll(".mb-object-section-heading")].map((el) =>
    el.textContent?.trim() ?? "",
  );
  const feedRowCount = view.querySelectorAll(".mb-object-item").length;
  const visibleDisclosures = [...view.querySelectorAll(".mb-object-disclosure")].filter(
    (b) => !b.hidden && getComputedStyle(b).display !== "none",
  ).length;
  const loadMoreVisible = Boolean(
    view.querySelector(".folder-activity-pagination-sentinel .mb-infinite-scroll-sentinel") &&
      !view.querySelector(".folder-activity-pagination")?.hidden,
  );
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
  const actorChip = view.querySelector(".folder-activity-actor-chip")?.textContent?.trim() ?? null;
  const coverageText = view.querySelector(".folder-activity-coverage")?.textContent?.trim() ?? null;
  const toolbarHasRefresh = [...view.querySelectorAll(".folder-activity-toolbar button")].some(
    (b) => (b.textContent?.trim().toLowerCase() ?? "") === "refresh",
  );
  const noticeCount = view.querySelectorAll(".notice").length;
  return {
    theme: document.documentElement.getAttribute("data-theme") || "light",
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    counterpartHref,
    telemetryBandsAboveFeed,
    gapBelowToolbarPx,
    sectionHeadings,
    feedRowCount,
    visibleDisclosures,
    loadMoreVisible,
    nestedScrollboxes,
    kindChips,
    actorChip,
    coverageText,
    toolbarHasRefresh,
    noticeCount,
    colors: {
      bg: getComputedStyle(document.body).backgroundColor,
      text: getComputedStyle(document.body).color,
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

  // ── 1. GitHub checkout root Overview -> All activity -> streamlined Activity (Y) ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await within("nav", budgets.nav, () => navigate(`${githubBase}/view/`));
  await reach(
    "github_overview_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      if (!shown || shown.tab.dataset.tab !== "overview") return false;
      const allLink = shown.view.querySelector(".repo-pulse-all-activity");
      const recentItems = shown.view.querySelectorAll(".repo-pulse-activity-row").length;
      return Boolean(allLink && recentItems > 0);
    })()`,
  );

  const overviewCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const recentSection = shown.view.querySelector('.folder-overview-panel[data-section="recent-activity"]');
    const tabs = [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab);
    return {
      tabs,
      allActivityHref: recentSection?.querySelector(".repo-pulse-all-activity")?.getAttribute("href"),
      recentHeadingHasTally: (recentSection?.querySelector(".folder-overview-panel-heading")?.innerHTML ?? "").includes("heading-tally"),
      recentTitles: [...(recentSection?.querySelectorAll(".repo-pulse-activity-title") ?? [])].map((e) => e.textContent?.trim()),
    };
  })()`);
  assert.deepEqual(
    overviewCheck.tabs.slice(0, 5),
    ["overview", "pulse", "activity", "contributors", "treemap"],
    `expected tab order Overview · Pulse · Activity · Contributors · Treemap, got ${JSON.stringify(overviewCheck.tabs)}`,
  );
  assert.equal(overviewCheck.allActivityHref, "/view/#activity");
  assert.equal(overviewCheck.recentHeadingHasTally, false);
  report.overview = overviewCheck;

  // Click Overview `All activity` link -> opens streamlined Activity (Y) with feed immediately at top!
  await d.evaluate(`document.querySelector(".repo-pulse-all-activity").click()`);
  await reach(
    "github_activity_ready",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(
        m &&
          m.counterpartHref === "https://github.com/octo/demo/activity" &&
          m.feedRowCount >= 10 &&
          m.visibleDisclosures >= 1 &&
          m.kindChips.length >= 5,
      );
    })()`,
  );

  const light = await d.evaluate(MEASURE_ACTIVITY);
  assert.equal(light.toolbarHasRefresh, false, "Activity toolbar must not render a Refresh button");
  assert.equal(
    light.telemetryBandsAboveFeed,
    0,
    "Activity tab must contain ZERO telemetry/releases/refs bands above the feed",
  );
  assert.ok(
    light.gapBelowToolbarPx !== null && light.gapBelowToolbarPx <= 48,
    `Feed must appear immediately below toolbar (gap=${light.gapBelowToolbarPx}px)`,
  );
  assert.equal(light.noticeCount, 0);
  assert.equal(light.nestedScrollboxes, 0, "Activity feed must not create a nested scrollbox");
  assert.ok(light.paneOverflowPx <= 1, `wide viewport overflowed by ${light.paneOverflowPx}px`);
  assert.ok(light.sectionHeadings.length >= 2);
  assert.ok(light.visibleDisclosures >= 1);
  assert.equal(light.loadMoreVisible, true, "expected Load more pagination button on >50 rows");

  const leadAlign = await d.evaluate(`(() => {
    const rows = [...document.querySelectorAll(".mb-object-row--wide-row")].filter(
      (r) => r.checkVisibility(),
    );
    const bad = [];
    let checked = 0;
    for (const row of rows) {
      const lead = row.querySelector(".mb-object-slot-lead");
      const title = row.querySelector(".mb-object-slot-title");
      const meta = row.querySelector(".mb-object-slot-meta");
      if (!lead || !title || !meta) continue;
      const lr = lead.getBoundingClientRect();
      const tr = title.getBoundingClientRect();
      const mr = meta.getBoundingClientRect();
      if (mr.height <= 0 || tr.height <= 0 || mr.top < tr.bottom - 1) continue;
      checked += 1;
      const leadMid = (lr.top + lr.bottom) / 2;
      const titleMid = (tr.top + tr.bottom) / 2;
      const delta = Math.abs(leadMid - titleMid);
      if (delta > 2.5) {
        bad.push({ delta, leadMid, titleMid, metaMid: (mr.top + mr.bottom) / 2 });
      }
    }
    return { checked, bad };
  })()`);
  assert.ok(leadAlign.checked >= 1, "expected at least one multiline Activity row");
  assert.deepEqual(
    leadAlign.bad,
    [],
    `Activity leading icons must align to the first line: ${JSON.stringify(leadAlign.bad)}`,
  );

  report.githubLight = {
    counterpartHref: light.counterpartHref,
    telemetryBandsAboveFeed: light.telemetryBandsAboveFeed,
    gapBelowToolbarPx: light.gapBelowToolbarPx,
    sectionHeadings: light.sectionHeadings.slice(0, 4),
    feedRowCount: light.feedRowCount,
    nestedScrollboxes: light.nestedScrollboxes,
    paneOverflowPx: light.paneOverflowPx,
  };

  // Kind filter chip: filter to Pulls, then return to All.
  await d.evaluate(
    `document.querySelector('.folder-activity-kind-chip[data-chip-value="pulls"]').click()`,
  );
  await reach(
    "interact",
    `document.querySelector('.folder-activity-kind-chip[data-chip-value="pulls"]')?.getAttribute("aria-checked") === "true" && document.querySelectorAll(".mb-object-item").length < ${light.feedRowCount}`,
  );
  const pullsFilteredCount = await d.evaluate(
    `document.querySelectorAll(".mb-object-item").length`,
  );
  assert.ok(pullsFilteredCount >= 1 && pullsFilteredCount < light.feedRowCount);
  await d.evaluate(
    `document.querySelector('.folder-activity-kind-chip[data-chip-value="all"]').click()`,
  );
  await reach(
    "interact",
    `document.querySelectorAll(".mb-object-item").length >= ${light.feedRowCount}`,
  );

  // Expand clumped UpdateRow inline via `/api/updates/item` -> child commit summaries appear!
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
  assert.ok(clumpedChildCount >= 2);

  // Scroll `#preview-pane` to bottom -> auto-scroll sentinel appends page 2 rows!
  const beforeLoadMore = await d.evaluate(`document.querySelectorAll(".mb-object-item").length`);
  await d.evaluate(`(() => {
    const pane = document.getElementById("preview-pane");
    if (pane) {
      pane.scrollTop = pane.scrollHeight;
    }
  })()`);
  await reach(
    "interact",
    `document.querySelectorAll(".mb-object-item").length > ${beforeLoadMore}`,
  );
  const afterLoadMore = await d.evaluate(`document.querySelectorAll(".mb-object-item").length`);
  assert.ok(afterLoadMore > beforeLoadMore);

  // Shell Refresh (`1`): re-fetches `/api/updates` and preserves decoded feed avatar `<img>` identity!
  await d.evaluate(`(() => {
    window.__actFeedImgBefore = document.querySelector(".mb-object-item img");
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
  assert.ok(updatesCallsAfter > updatesCallsBefore);
  const avatarDiag = await d.evaluate(`(() => {
    const feedImg = document.querySelector(".mb-object-item img");
    return {
      hasBefore: Boolean(window.__actFeedImgBefore),
      sameNode: Boolean(window.__actFeedImgBefore && feedImg === window.__actFeedImgBefore),
      complete: Boolean(feedImg && feedImg.complete),
      naturalWidth: feedImg ? feedImg.naturalWidth : -1,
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
    `Shell Refresh (1) must preserve decoded feed avatar <img> DOM node (diag=${JSON.stringify(avatarDiag)})`,
  );
  report.interactions = {
    pullsFilteredCount,
    clumpedChildCount,
    beforeLoadMore,
    afterLoadMore,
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
  assert.notEqual(dark.colors.bg, light.colors.bg);
  assert.notEqual(dark.colors.text, light.colors.text);
  await resize(820, 900);
  await d.frames(2);
  const narrowDark = await d.evaluate(MEASURE_ACTIVITY);
  assert.ok(
    narrowDark.paneOverflowPx <= 1,
    `narrow dark viewport overflowed by ${narrowDark.paneOverflowPx}px`,
  );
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
      return Boolean(m && m.actorChip && m.counterpartHref === "https://github.com/octo/demo/activity");
    })()`,
  );
  const afterContribHandoff = await d.evaluate(MEASURE_ACTIVITY);
  assert.ok(afterContribHandoff.actorChip);
  // Clear contributor filter chip cleanly.
  await d.evaluate(`document.querySelector(".folder-activity-actor-chip").click()`);
  await reach("interact", `!document.querySelector(".folder-activity-actor-chip")`);
  report.contributorsHandoff = { actorChip: afterContribHandoff.actorChip };

  // Press `o` back to Overview -> Counterpart restores to default repo view.
  await press("o");
  await reach(
    "interact",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      const href = shown?.pane?.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href");
      return Boolean(shown && shown.tab.dataset.tab === "overview" && href === "https://github.com/octo/demo/tree/trunk");
    })()`,
  );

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
      return Boolean(m && m.counterpartHref === "https://github.com/octo/demo/activity" && m.feedRowCount > 0);
    })()`,
  );
  const directHashRecreatedLoading = await d.evaluate(`window.__recreatedLoading ?? 0`);
  assert.equal(
    directHashRecreatedLoading,
    0,
    `direct /view/#activity recreated loading nodes ${directHashRecreatedLoading} time(s)`,
  );
  report.directHash = { ok: true, recreatedLoading: directHashRecreatedLoading };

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
      u.includes("pulse-tab.css") ||
      u.includes("contributors.css") ||
      u.includes("/api/updates"),
  );
  assert.ok(!subCheck.tabs.includes("activity"));
  assert.equal(subActivityReqs.length, 0);
  report.subfolder = { tabs: subCheck.tabs, activityRequests: subActivityReqs.length };

  // ── 4. Local-only Git repo: Activity renders offline with "Local Git only" and 0 GitHub calls ──
  await resetToBlank();
  const localStartIdx = recordedUrls.length;
  await within("nav", budgets.nav, () => navigate(`${localGitBase}/view/#activity`));
  await reach(
    "local_activity_ready",
    `(() => {
      const m = ${MEASURE_ACTIVITY};
      return Boolean(
        m &&
          m.feedRowCount > 0 &&
          m.coverageText === "Local Git only" &&
          m.telemetryBandsAboveFeed === 0,
      );
    })()`,
  );
  const localMeasured = await d.evaluate(MEASURE_ACTIVITY);
  const localUrls = recordedUrls.slice(localStartIdx).filter((u) => u.startsWith(localGitBase));
  const localGhReqs = localUrls.filter((u) => u.includes("/api/plugin/github/"));
  assert.equal(localGhReqs.length, 0);
  assert.equal(localMeasured.noticeCount, 0);
  report.localOnly = {
    coverageText: localMeasured.coverageText,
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
      u.includes("pulse-tab.css") ||
      u.includes("contributors.css") ||
      u.includes("/api/updates"),
  );
  assert.ok(!plainCheck.tabs.includes("activity"));
  assert.equal(plainActivityReqs.length, 0);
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
