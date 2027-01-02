// `Contributors` (`C`) root folder view, in-app Contributor Profile panel, Overview Top
// Contributors drill-down, and GitHub counterpart routing verified in real headless Chrome
// against live `metab` servers (GitHub checkout + subfolder, local-only Git repo, plain folder).
//
//   node tests/dom/contributors-chrome.mjs <profile dir> <plan json>
//
// Checks in both light and dark themes:
// - Overview Top Contributors merges Alice's two local Git emails into one canonical GitHub
//   identity (`Alice Octocat`, `@OctoAlice`, 5 commits) with decoded avatar and `All contributors`.
// - Clicking Alice's Overview Top Contributor row drills straight into `Contributors` (`C`)
//   preselecting `#contributor=gh%3AOctoAlice` and updating corner `View on GitHub` to
//   `https://github.com/octo/demo/graphs/contributors`.
// - Contributor Profile renders 48px `?s=80` avatar, bio, company, location, website, member
//   since, public repos, followers, `View profile on GitHub`, collapsible `Merged Git identities`
//   disclosure revealing both emails only when expanded, top touched areas, recent commits
//   (`/commit/<sha>`), and recent pull requests (`/pull/<n>`).
// - Aggregate timeline buckets and every contributor row's sparkline buckets align horizontally
//   to within 0.5 px across both light and dark themes, with zero horizontal overflow at wide
//   (1920 px) and narrow (820 px) viewports.
// - Keyboard `o` / `c` toggles Overview <-> Contributors and updates/restores counterpart URL.
// - Shell Refresh (`1`) preserves both directory row and 48 px profile avatar `<img>` identity.
// - Local-only Git repo renders Contributors cleanly offline with 0 GitHub calls & 0 notices.
// - GitHub repo subfolder (`/view/src/`) and plain folder (`/view/`) do NOT offer `Contributors`
//   and make 0 `contributors-*.js`, `contributors.css`, or `/api/git/contributors` requests.
import assert from "node:assert/strict";
import path from "node:path";

const HERE = import.meta.dirname;
const { launchBrowser, driver } = await import(
  path.resolve(HERE, "../../explorations/performance-loop/transitions-recorder.mjs")
);

const [profileDir, planJson] = process.argv.slice(2);
if (!profileDir || !planJson) {
  throw new Error("usage: contributors-chrome.mjs <profile dir> <plan json>");
}

const { githubBase, localGitBase, plainFolderBase, budgets } = JSON.parse(planJson);
const TOLERANCE_PX = 0.5;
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

const MEASURE_CONTRIBUTORS = `(() => {
  const shown = ${COMMITTED_VIEW};
  if (!shown || shown.tab.dataset.tab !== "contributors") {
    return null;
  }
  const { pane, view } = shown;
  const timelineSlots = [
    ...view.querySelectorAll(".folder-contributors-timeline-chart .folder-contributors-bucket-slot"),
  ].map((el) => {
    const r = el.getBoundingClientRect();
    return { left: r.left, width: r.width };
  });
  const rows = [...view.querySelectorAll(".folder-contributors-row")].map((row) => {
    const slots = [
      ...row.querySelectorAll(".folder-contributors-row-sparkline .folder-contributors-bucket-slot"),
    ].map((el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, width: r.width };
    });
    const img = row.querySelector("img");
    return {
      id: row.closest("[data-contributor-id]")?.getAttribute("data-contributor-id") ?? null,
      text: row.textContent?.replace(/\\s+/g, " ").trim() ?? "",
      slots,
      imgComplete: Boolean(img && img.complete && img.naturalWidth > 0),
    };
  });
  let maxLeftDelta = 0;
  let maxWidthDelta = 0;
  for (const row of rows) {
    if (row.slots.length !== timelineSlots.length) {
      maxLeftDelta = Number.POSITIVE_INFINITY;
      maxWidthDelta = Number.POSITIVE_INFINITY;
      break;
    }
    for (let i = 0; i < timelineSlots.length; i += 1) {
      maxLeftDelta = Math.max(maxLeftDelta, Math.abs(row.slots[i].left - timelineSlots[i].left));
      maxWidthDelta = Math.max(
        maxWidthDelta,
        Math.abs(row.slots[i].width - timelineSlots[i].width),
      );
    }
  }
  const profileEl = view.querySelector(".folder-contributors-profile");
  const profileImg = view.querySelector(".folder-contributors-profile-identity img");
  const profileImgRect = profileImg ? profileImg.getBoundingClientRect() : null;
  const firstBar = view.querySelector(
    ".folder-contributors-timeline-chart .folder-contributors-bar-active",
  );
  const counterpartHref =
    pane.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href") ?? null;
  const githubLink = view.querySelector(".folder-contributors-github-link");
  const idToggle = view.querySelector(".folder-contributors-identities-toggle");
  const idToggleStyle = idToggle ? getComputedStyle(idToggle) : null;
  const profileStyle = profileEl ? getComputedStyle(profileEl) : null;
  return {
    theme: document.documentElement.getAttribute("data-theme") || "light",
    paneOverflowPx: pane.scrollWidth - pane.clientWidth,
    counterpartHref,
    bucketCount: timelineSlots.length,
    timelineCaption:
      view.querySelector(".folder-contributors-timeline-caption")?.textContent?.trim() ?? null,
    visibleAxisTicks: [
      ...view.querySelectorAll(".folder-contributors-axis-labels .pulse-timeline-tick"),
    ]
      .filter((el) => getComputedStyle(el).display !== "none")
      .map((el) => {
        const r = el.getBoundingClientRect();
        return {
          index: Number(el.getAttribute("data-tick-index")),
          text: el.textContent?.trim() ?? "",
          left: r.left,
          right: r.right,
        };
      }),
    sparklineGuideCount:
      view.querySelectorAll(
        ".folder-contributors-row-sparkline .folder-contributors-bucket-slot[data-guide-densities]",
      ).length,
    rowVisibleGuideIndices: [...view.querySelectorAll(".folder-contributors-row-sparkline")].map(
      (sparkline) =>
        [
          ...sparkline.querySelectorAll(".folder-contributors-bucket-slot[data-guide-densities]"),
        ]
          .filter((slot) => getComputedStyle(slot, "::before").display !== "none")
          .map((slot) => Number(slot.getAttribute("data-bucket-index"))),
    ),
    rowCount: rows.length,
    rows: rows.map((r) => ({ id: r.id, text: r.text, imgComplete: r.imgComplete })),
    maxLeftDelta,
    maxWidthDelta,
    selectedId: profileEl?.getAttribute("data-selected-contributor") ?? null,
    profileText: profileEl?.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    profileImg: profileImg
      ? {
          src: profileImg.getAttribute("src"),
          widthAttr: profileImg.getAttribute("width"),
          renderedWidth: profileImgRect?.width ?? 0,
          complete: Boolean(profileImg.complete && profileImg.naturalWidth > 0),
        }
      : null,
    githubLink: githubLink
      ? {
          href: githubLink.getAttribute("href"),
          webView: githubLink.getAttribute("data-web-view"),
        }
      : null,
    websiteHref: view.querySelector(".folder-contributors-fact-link")?.getAttribute("href") ?? null,
    identitiesExpanded: idToggle?.getAttribute("aria-expanded") ?? null,
    identitiesControls: idToggle?.getAttribute("aria-controls") ?? null,
    identitiesBg: idToggleStyle?.backgroundColor ?? null,
    identitiesBorderTopWidth: idToggleStyle?.borderTopWidth ?? null,
    profileBg: profileStyle?.backgroundColor ?? null,
    profileBorderTopWidth: profileStyle?.borderTopWidth ?? null,
    profilePaddingTop: profileStyle?.paddingTop ?? null,
    nativeSelectCount: view.querySelectorAll("select").length,
    sortTriggerText:
      view.querySelector('.folder-contributors-sort [data-chip-menu-toggle="contributors-sort"]')?.textContent?.trim() ??
      null,
    identityEmails: [...view.querySelectorAll(".folder-contributors-identity-item")].map(
      (el) => el.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    ),
    areaRows: [...view.querySelectorAll(".folder-contributors-area-row")].map(
      (el) => el.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    ),
    areaTrackAlignment: (() => {
      const rects = [...view.querySelectorAll(".folder-contributors-area-track")].map((el) =>
        el.getBoundingClientRect(),
      );
      const pctTexts = [...view.querySelectorAll(".folder-contributors-area-count")].map(
        (el) => el.textContent?.trim() ?? "",
      );
      const lefts = rects.map((r) => r.left);
      const rights = rects.map((r) => r.right);
      return {
        count: rects.length,
        pctTexts,
        maxLeftDelta: lefts.length >= 2 ? Math.max(...lefts) - Math.min(...lefts) : 0,
        maxRightDelta: rights.length >= 2 ? Math.max(...rights) - Math.min(...rights) : 0,
      };
    })(),
    commitHrefs: [...view.querySelectorAll(".folder-contributors-commit-row")].map((el) =>
      el.getAttribute("href"),
    ),
    commitShas: [...view.querySelectorAll(".folder-contributors-commit-row .git-commit-sha")].map(
      (el) => el.textContent?.trim() ?? "",
    ),
    pullHrefs: [...view.querySelectorAll(".folder-contributors-pr-row")].map((el) =>
      el.getAttribute("href"),
    ),
    noticeCount: view.querySelectorAll(".notice").length,
    colors: {
      bg: getComputedStyle(document.body).backgroundColor,
      text: getComputedStyle(document.body).color,
      barBg: firstBar ? getComputedStyle(firstBar).backgroundColor : null,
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
          overviewRows: [...document.querySelectorAll(".repo-pulse-contributor-row")].map((r) => ({
            href: r.getAttribute("href"),
            text: r.textContent?.replace(/\\s+/g, " ").trim(),
          })),
          contribRows: document.querySelectorAll(".folder-contributors-row").length,
          selected: document.querySelector(".folder-contributors-profile")?.getAttribute("data-selected-contributor") ?? null,
          profileText: document.querySelector(".folder-contributors-profile")?.textContent?.slice(0, 200) ?? null,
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
    recordedUrls.push(params.request.url);
  });

  cdp.on("Fetch.requestPaused", async (params) => {
    const url = params.request.url;
    try {
      if (url.startsWith("https://avatars.githubusercontent.com/")) {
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
        return;
      }
      await cdp.send("Fetch.continueRequest", { requestId: params.requestId });
    } catch {
      // Ignore requests abandoned on navigation.
    }
  });

  await cdp.send("Fetch.enable", {
    patterns: [{ urlPattern: "https://avatars.githubusercontent.com/*", requestStage: "Request" }],
  });

  // ── 1. GitHub checkout root: Overview Top Contributors enrichment & drill-down ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await within("github_nav", budgets.nav, () => navigate(`${githubBase}/view/`));
  await reach(
    "github_overview_enriched",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      if (!shown || shown.tab.dataset.tab !== "overview") return false;
      const rows = [...shown.view.querySelectorAll(".repo-pulse-contributor-row")];
      const allLink = shown.view.querySelector(".repo-pulse-all-contributors");
      const firstCommits = rows[0]?.querySelector(".repo-pulse-contributor-commits")?.textContent?.trim();
      const firstImg = rows[0]?.querySelector("img");
      return Boolean(
        allLink &&
        rows.length >= 2 &&
        rows[0].textContent?.includes("Alice Octocat") &&
        firstCommits === "5" &&
        firstImg &&
        firstImg.complete &&
        firstImg.naturalWidth > 0
      );
    })()`,
  );

  const overviewCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_VIEW};
    const rows = [...shown.view.querySelectorAll(".repo-pulse-contributor-row")];
    return {
      tabs: [...shown.pane.querySelectorAll(":scope > .tab-bar > .tab-btn")].map((b) => b.dataset.tab),
      counterpartHref:
        shown.pane.querySelector(":scope > .view-header .counterpart-open")?.getAttribute("href") ?? null,
      allLinkText: shown.view.querySelector(".repo-pulse-all-contributors")?.textContent?.trim() ?? null,
      firstRowHref: rows[0]?.getAttribute("href") ?? null,
      firstRowText: rows[0]?.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    };
  })()`);
  assert.ok(
    overviewCheck.tabs.includes("contributors"),
    `expected contributors tab on GitHub repo root, got ${JSON.stringify(overviewCheck.tabs)}`,
  );
  assert.equal(overviewCheck.counterpartHref, "https://github.com/octo/demo/tree/trunk");
  assert.equal(overviewCheck.allLinkText, "All contributors");
  assert.equal(overviewCheck.firstRowHref, "/view/#contributor=gh%3AOctoAlice");

  // Click Alice's Top Contributor row -> drills straight into Contributors tab preselecting Alice!
  await d.evaluate(`document.querySelector(".repo-pulse-contributor-row")?.click()`);
  await reach(
    "github_contributors_ready",
    `(() => {
      const m = ${MEASURE_CONTRIBUTORS};
      if (!m) return false;
      return Boolean(
        m.selectedId === "gh:OctoAlice" &&
        m.counterpartHref === "https://github.com/octo/demo/graphs/contributors" &&
        m.profileImg &&
        m.profileImg.complete &&
        m.profileText.includes("Maintains octo/demo.") &&
        m.areaRows.length >= 2 &&
        m.commitHrefs.length >= 3 &&
        m.pullHrefs.length >= 2 &&
        m.rows.length >= 2 &&
        m.rows[0].imgComplete
      );
    })()`,
  );
  await d.evaluate("document.fonts.ready");
  await d.frames(2);
  const light = await d.evaluate(MEASURE_CONTRIBUTORS);
  assert.ok(light, "failed to measure Contributors view in light theme");

  // The status slot's mark for GitHub accounts on their way is out of the flow: mounting
  // it moves nothing, and it sits at the far end of the heading's line.
  const markPaint = await d.evaluate(`(() => {
    const head = document.querySelector(".folder-contributors-summary-head");
    const slot = head?.querySelector(".folder-contributors-identity-status");
    const heading = head?.querySelector(".folder-contributors-heading");
    if (!head || !slot || !heading || slot.children.length > 0) return null;
    const probes = [
      ".folder-contributors-heading",
      ".folder-contributors-summary-stats",
      ".folder-contributors-timeline-body",
      ".folder-contributors-row",
      ".folder-contributors-profile",
    ];
    const rects = () => probes.map((selector) => {
      const r = document.querySelector(selector).getBoundingClientRect();
      return [r.left, r.top, r.width, r.height];
    });
    const before = rects();
    const mark = window.metabrowser.createLoadingProgress("updating", "Loading GitHub accounts");
    slot.append(mark);
    const after = rects();
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
    };
    const measured = { before, after, mark: box(mark), heading: box(heading), head: box(head) };
    mark.remove();
    return measured;
  })()`);
  assert.ok(markPaint, "the Contributors heading must carry an empty identity status slot");
  assert.deepEqual(
    markPaint.after,
    markPaint.before,
    "mounting the identity status mark must move nothing",
  );
  assert.ok(
    markPaint.mark.right - markPaint.mark.left > 0 &&
      markPaint.mark.bottom - markPaint.mark.top > 0,
    `the identity status mark must take up room: ${JSON.stringify(markPaint.mark)}`,
  );
  assert.ok(
    Math.abs(markPaint.mark.right - markPaint.head.right) <= TOLERANCE_PX,
    `the identity status mark must sit at the far end of the heading's line: ${JSON.stringify(markPaint)}`,
  );
  assert.ok(
    markPaint.mark.top >= markPaint.heading.top - TOLERANCE_PX &&
      markPaint.mark.bottom <= markPaint.heading.bottom + TOLERANCE_PX,
    `the identity status mark must stay on the heading's line: ${JSON.stringify(markPaint)}`,
  );

  // Verify shared X-axis alignment (<= 0.5px), profile metadata, areas, commits, PRs, zero overflow.
  assert.ok(light.bucketCount >= 2, `expected >= 2 timeline buckets, got ${light.bucketCount}`);
  assert.ok(
    light.timelineCaption?.startsWith("Commits per "),
    `expected explicit Contributors timeline caption, got: ${light.timelineCaption}`,
  );
  assert.ok(
    light.visibleAxisTicks.length >= 2,
    `expected >= 2 visible Contributors axis ticks, got: ${JSON.stringify(light.visibleAxisTicks)}`,
  );
  for (let i = 1; i < light.visibleAxisTicks.length; i += 1) {
    assert.ok(
      light.visibleAxisTicks[i].left >= light.visibleAxisTicks[i - 1].right - 0.5,
      `Contributors axis ticks overlapped: ${JSON.stringify(light.visibleAxisTicks)}`,
    );
  }
  assert.ok(
    light.sparklineGuideCount >= light.rowCount * 2,
    `expected aligned vertical guides on every contributor sparkline, got ${light.sparklineGuideCount}`,
  );
  const lightVisibleTickIndices = light.visibleAxisTicks.map((t) => t.index);
  assert.equal(light.rowVisibleGuideIndices.length, light.rowCount);
  for (const rowGuides of light.rowVisibleGuideIndices) {
    assert.deepEqual(
      rowGuides,
      lightVisibleTickIndices,
      `wide light sparkline ::before guides (${JSON.stringify(rowGuides)}) did not match visible axis ticks (${JSON.stringify(lightVisibleTickIndices)})`,
    );
  }
  assert.ok(
    light.maxLeftDelta <= TOLERANCE_PX,
    `sparkline bucket left drifted from aggregate timeline by ${light.maxLeftDelta}px`,
  );
  assert.ok(
    light.maxWidthDelta <= TOLERANCE_PX,
    `sparkline bucket width drifted from aggregate timeline by ${light.maxWidthDelta}px`,
  );
  const assertAreaTrackAlignment = (snapshot, label) => {
    assert.ok(
      snapshot.areaTrackAlignment.count >= 2,
      `${label}: expected >= 2 Top Touched Areas rows: ${JSON.stringify(snapshot.areaTrackAlignment)}`,
    );
    const pctLengths = new Set(snapshot.areaTrackAlignment.pctTexts.map((s) => s.length));
    assert.ok(
      pctLengths.size >= 2,
      `${label}: Top Touched Areas must span differing percentage character widths (got ${JSON.stringify(snapshot.areaTrackAlignment.pctTexts)})`,
    );
    assert.ok(
      snapshot.areaTrackAlignment.maxLeftDelta <= TOLERANCE_PX &&
        snapshot.areaTrackAlignment.maxRightDelta <= TOLERANCE_PX,
      `${label}: Contributors Top Touched Areas share bars drifted: ${JSON.stringify(snapshot.areaTrackAlignment)}`,
    );
  };
  assertAreaTrackAlignment(light, "wide light");
  assert.ok(
    light.paneOverflowPx <= 1,
    `wide light Contributors pane overflowed by ${light.paneOverflowPx}px`,
  );
  assert.equal(light.counterpartHref, "https://github.com/octo/demo/graphs/contributors");
  assert.equal(light.profileImg.widthAttr, "48");
  assert.ok(
    light.profileImg.src.includes("?s=80"),
    `expected ?s=80 profile avatar, got ${light.profileImg.src}`,
  );
  assert.ok(
    Math.abs(light.profileImg.renderedWidth - 48) <= 1.0,
    `expected 48px rendered profile avatar, got ${light.profileImg.renderedWidth}`,
  );
  assert.deepEqual(light.githubLink, {
    href: "https://github.com/OctoAlice",
    webView: "open",
  });
  assert.equal(light.websiteHref, "https://example.com/alice");
  for (const snippet of [
    "Alice Octocat",
    "@OctoAlice",
    "Maintains octo/demo.",
    "@octo",
    "San Francisco",
    "Public repos:",
    "18",
    "Followers:",
    "42",
  ]) {
    assert.ok(
      light.profileText.includes(snippet),
      `expected profile to include ${JSON.stringify(snippet)}, got: ${light.profileText}`,
    );
  }
  assert.ok(
    light.areaRows.some((a) => a.includes("src")),
    `missing src area: ${light.areaRows}`,
  );
  assert.ok(
    light.areaRows.some((a) => a.includes("docs")),
    `missing docs area: ${light.areaRows}`,
  );
  assert.ok(
    light.commitHrefs.every((h) => /^\/commit\/[0-9a-f]{40}$/.test(h)),
    `unexpected commit hrefs: ${JSON.stringify(light.commitHrefs)}`,
  );
  assert.ok(
    light.commitShas.every((s) => /^[0-9a-f]{7}$/.test(s)),
    `unexpected short commit SHAs: ${JSON.stringify(light.commitShas)}`,
  );
  assert.deepEqual(light.pullHrefs, ["/pull/42", "/pull/41"]);
  assert.equal(light.identitiesExpanded, "false");
  assert.ok(light.identitiesControls, "identities disclosure toggle must declare aria-controls");
  assert.equal(
    light.identitiesBg,
    "rgba(0, 0, 0, 0)",
    "section-disclosure-trigger button must reset native OS background",
  );
  assert.equal(
    light.identitiesBorderTopWidth,
    "0px",
    "section-disclosure-trigger button must reset native OS border",
  );
  assert.equal(
    light.profileBg,
    "rgba(0, 0, 0, 0)",
    "Contributor profile panel must sit on --bg rather than a shaded box",
  );
  assert.equal(
    light.profileBorderTopWidth,
    "0px",
    "Wide-pane Contributor profile must reset top border to 0px beside the directory",
  );
  assert.equal(
    light.profilePaddingTop,
    "0px",
    "Wide-pane Contributor profile must reset top padding to 0px beside the directory",
  );
  assert.equal(light.nativeSelectCount, 0, "Contributors toolbar must not use a native <select>");
  assert.equal(
    light.sortTriggerText,
    "Commits",
    "Contributors sort menu trigger must default to Commits",
  );
  assert.deepEqual(light.identityEmails, [], "emails must stay hidden until disclosure opens");

  // Sort dropdown uses mb.filterControls.menuGroupHtml: open, pick "Recent activity", then reset to "Commits".
  await within("sort_menu_interaction", budgets.interact, async () => {
    await d.evaluate(
      `document.querySelector('.folder-contributors-sort [data-chip-menu-toggle="contributors-sort"]')?.click()`,
    );
    assert.ok(
      await d.waitFor(
        `document.querySelector('.folder-contributors-sort .chip-menu')?.getAttribute("aria-expanded") === "true"`,
        budgets.interact * 1000,
      ),
      "Contributors sort filterControls menu did not open",
    );
    await d.evaluate(
      `document.querySelector('.folder-contributors-sort [data-chip-value="recent"]')?.click()`,
    );
    assert.ok(
      await d.waitFor(
        `(() => {
          const t = document.querySelector('.folder-contributors-sort [data-chip-menu-toggle="contributors-sort"]');
          return Boolean(t && t.textContent?.trim() === "Recent activity" && t.getAttribute("data-active") === "true");
        })()`,
        budgets.interact * 1000,
      ),
      "picking Recent activity did not update Contributors sort menu trigger",
    );
    await d.evaluate(
      `document.querySelector('.folder-contributors-sort [data-chip-menu-toggle="contributors-sort"]')?.click()`,
    );
    await d.waitFor(
      `document.querySelector('.folder-contributors-sort .chip-menu')?.getAttribute("aria-expanded") === "true"`,
      budgets.interact * 1000,
    );
    await d.evaluate(
      `document.querySelector('.folder-contributors-sort [data-chip-any]')?.click()`,
    );
    assert.ok(
      await d.waitFor(
        `(() => {
          const t = document.querySelector('.folder-contributors-sort [data-chip-menu-toggle="contributors-sort"]');
          return Boolean(t && t.textContent?.trim() === "Commits" && t.getAttribute("data-active") === "false");
        })()`,
        budgets.interact * 1000,
      ),
      "resetting Contributors sort menu back to Commits failed",
    );
  });

  // Open Merged Git identities disclosure -> reveals BOTH emails!
  await within("identities_disclosure", budgets.interact, async () => {
    await d.evaluate(`document.querySelector(".folder-contributors-identities-toggle")?.click()`);
    assert.ok(
      await d.waitFor(
        `document.querySelectorAll(".folder-contributors-identity-item").length === 2`,
        budgets.interact * 1000,
      ),
      "merged Git identities did not reveal both emails",
    );
    const emails = await d.evaluate(
      `[...document.querySelectorAll(".folder-contributors-identity-item")].map((e) => e.textContent.trim())`,
    );
    assert.ok(
      emails.some((e) => e.includes("alice@work.example")) &&
        emails.some((e) => e.includes("alice@home.example")),
      `expected both Alice emails in disclosure, got ${JSON.stringify(emails)}`,
    );
  });

  // ── 2. Dark theme & narrow-band overflow check ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "dark" }],
  });
  await d.evaluate(`(() => {
    document.documentElement.classList.remove("theme-anim");
    document.documentElement.setAttribute("data-theme", "dark");
  })()`);
  await d.frames(2);
  const dark = await d.evaluate(MEASURE_CONTRIBUTORS);
  assert.ok(dark, "failed to measure Contributors view in dark theme");
  assert.notEqual(dark.colors.bg, light.colors.bg, "dark theme bg must differ from light");
  assert.notEqual(dark.colors.text, light.colors.text, "dark theme ink must differ from light");
  assert.ok(
    dark.maxLeftDelta <= TOLERANCE_PX && dark.maxWidthDelta <= TOLERANCE_PX,
    `dark theme sparkline alignment drifted (${dark.maxLeftDelta}, ${dark.maxWidthDelta})`,
  );
  assertAreaTrackAlignment(dark, "wide dark");
  assert.ok(
    dark.paneOverflowPx <= 1,
    `dark Contributors pane overflowed by ${dark.paneOverflowPx}`,
  );
  for (let i = 1; i < dark.visibleAxisTicks.length; i += 1) {
    assert.ok(
      dark.visibleAxisTicks[i].left >= dark.visibleAxisTicks[i - 1].right - 0.5,
      `dark Contributors axis ticks overlapped: ${JSON.stringify(dark.visibleAxisTicks)}`,
    );
  }
  const darkVisibleTickIndices = dark.visibleAxisTicks.map((t) => t.index);
  for (const rowGuides of dark.rowVisibleGuideIndices) {
    assert.deepEqual(
      rowGuides,
      darkVisibleTickIndices,
      `dark sparkline ::before guides did not match visible axis ticks`,
    );
  }

  // Narrow viewport (820 px) in dark and light themes: 0 horizontal overflow + aligned sparklines + non-overlapping ticks/guides.
  await resize(820, 900);
  await d.frames(2);
  const narrowDark = await d.evaluate(MEASURE_CONTRIBUTORS);
  assert.ok(
    narrowDark.paneOverflowPx <= 1,
    `narrow dark Contributors pane overflowed by ${narrowDark.paneOverflowPx}`,
  );
  assert.ok(
    narrowDark.maxLeftDelta <= TOLERANCE_PX && narrowDark.maxWidthDelta <= TOLERANCE_PX,
    `narrow sparkline alignment drifted (${narrowDark.maxLeftDelta}, ${narrowDark.maxWidthDelta})`,
  );
  assertAreaTrackAlignment(narrowDark, "narrow dark");
  assert.ok(
    narrowDark.visibleAxisTicks.length >= 2,
    `expected >= 2 visible narrow Contributors axis ticks, got: ${JSON.stringify(narrowDark.visibleAxisTicks)}`,
  );
  for (let i = 1; i < narrowDark.visibleAxisTicks.length; i += 1) {
    assert.ok(
      narrowDark.visibleAxisTicks[i].left >= narrowDark.visibleAxisTicks[i - 1].right - 0.5,
      `narrow Contributors axis ticks overlapped: ${JSON.stringify(narrowDark.visibleAxisTicks)}`,
    );
  }
  const narrowVisibleTickIndices = narrowDark.visibleAxisTicks.map((t) => t.index);
  assert.equal(narrowDark.rowVisibleGuideIndices.length, narrowDark.rowCount);
  for (const rowGuides of narrowDark.rowVisibleGuideIndices) {
    assert.deepEqual(
      rowGuides,
      narrowVisibleTickIndices,
      `narrow sparkline ::before guides (${JSON.stringify(rowGuides)}) did not match visible axis ticks (${JSON.stringify(narrowVisibleTickIndices)})`,
    );
  }

  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await d.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
  await resize(1920, 900);
  await d.frames(2);

  // ── 3. Shell Refresh (`1`) preserves both directory & profile avatar <img> DOM identity ──
  let avatarPreserved = null;
  await within("avatar_refresh", budgets.interact, async () => {
    await d.evaluate(`(() => {
      window.__contribDirImgBefore = document.querySelector(".folder-contributors-row img");
      window.__contribProfImgBefore = document.querySelector(".folder-contributors-profile-identity img");
    })()`);
    const gitCallsBefore = recordedUrls.filter((u) => u.includes("/api/git/contributors")).length;
    await d.evaluate(`document.getElementById("nav-refresh")?.click()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const btn = document.getElementById("nav-refresh");
          return Boolean(btn && !btn.dataset.refreshing && btn.getAttribute("aria-disabled") !== "true");
        })()`,
        budgets.interact * 1000,
      ),
      "shell Refresh (`1`) on Contributors did not settle cleanly",
    );
    await d.frames(2);
    const gitCallsAfter = recordedUrls.filter((u) => u.includes("/api/git/contributors")).length;
    assert.ok(
      gitCallsAfter > gitCallsBefore,
      `expected shell Refresh (1) to re-fetch /api/git/contributors (${gitCallsBefore} -> ${gitCallsAfter})`,
    );
    avatarPreserved = await d.evaluate(`(() => {
      const dirImg = document.querySelector(".folder-contributors-row img");
      const profImg = document.querySelector(".folder-contributors-profile-identity img");
      return {
        dirPreserved: Boolean(dirImg && dirImg === window.__contribDirImgBefore),
        profPreserved: Boolean(profImg && profImg === window.__contribProfImgBefore),
        dirComplete: Boolean(dirImg && dirImg.complete && dirImg.naturalWidth > 0),
        profComplete: Boolean(profImg && profImg.complete && profImg.naturalWidth > 0),
      };
    })()`);
    assert.deepEqual(avatarPreserved, {
      dirPreserved: true,
      profPreserved: true,
      dirComplete: true,
      profComplete: true,
    });
  });

  // ── 4. Keyboard `o` restores default counterpart; `c` restores contributors counterpart ──
  await within("counterpart_toggle", budgets.interact, async () => {
    await press("o");
    assert.ok(
      await d.waitFor(
        `(() => {
          const tab = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active')?.dataset.tab;
          const href = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .counterpart-open')?.getAttribute("href");
          return tab === "overview" && href === "https://github.com/octo/demo/tree/trunk";
        })()`,
        budgets.interact * 1000,
      ),
      "pressing `o` did not switch to Overview and restore default GitHub counterpart URL",
    );
    await press("c");
    assert.ok(
      await d.waitFor(
        `(() => {
          const tab = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active')?.dataset.tab;
          const href = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .counterpart-open')?.getAttribute("href");
          return tab === "contributors" && href === "https://github.com/octo/demo/graphs/contributors";
        })()`,
        budgets.interact * 1000,
      ),
      "pressing `c` did not open Contributors and switch counterpart to /graphs/contributors",
    );
  });

  // ── 4b. Direct URL navigation to `/view/#contributors` opens Contributors directly (A6) ──
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload GitHub page before direct #contributors navigation",
  );
  await within("direct_hash_nav", budgets.nav, () => navigate(`${githubBase}/view/#contributors`));
  await reach(
    "github_direct_hash_ready",
    `(() => {
      const m = ${MEASURE_CONTRIBUTORS};
      return Boolean(
        m &&
        m.counterpartHref === "https://github.com/octo/demo/graphs/contributors" &&
        m.rows.length >= 2
      );
    })()`,
  );
  const directHashTab = await d.evaluate(
    `document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active')?.dataset.tab ?? null`,
  );
  assert.equal(directHashTab, "contributors");

  // ── 5. GitHub repo subfolder (`/view/src/`): NOT offered & ZERO contributors assets/APIs ──
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload GitHub root page",
  );
  recordedUrls.length = 0;
  await within("subfolder_nav", budgets.nav, () => navigate(`${githubBase}/view/src/`));
  await reach(
    "subfolder_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      if (!shown || shown.tab.dataset.tab !== "overview") return false;
      return Boolean(shown.view.querySelector(".file-type-summary-details-toggle"));
    })()`,
  );
  await d.frames(2);
  const subfolderTabs = await d.evaluate(
    `[...document.querySelectorAll('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn')].map((b) => b.dataset.tab)`,
  );
  assert.equal(
    subfolderTabs.includes("contributors"),
    false,
    `Contributors tab must NOT be offered on repo subfolder (/view/src/): ${JSON.stringify(subfolderTabs)}`,
  );
  const subfolderContribReqs = recordedUrls.filter((u) =>
    /contributors-view\.js|contributors-model\.js|contributors\.css|\/api\/git\/contributors|\/api\/plugin\/github\/contributors/i.test(
      u,
    ),
  );
  assert.deepEqual(
    subfolderContribReqs,
    [],
    `subfolder made unexpected contributors asset/API requests: ${JSON.stringify(subfolderContribReqs)}`,
  );

  // ── 6. Local-only Git repo (`/view/`): Contributors works offline with 0 GitHub calls, 0 notices, & real Layer 1 Load more pagination (A1) ──
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload subfolder page",
  );
  recordedUrls.length = 0;
  await within("local_nav", budgets.nav, () => navigate(`${localGitBase}/view/`));
  await reach(
    "local_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      return Boolean(
        document.documentElement?.dataset.shellToolsReady === "true" &&
          shown &&
          shown.tab.dataset.tab === "overview" &&
          shown.view.querySelector(".repo-pulse-contributor-row"),
      );
    })()`,
  );
  await press("c");
  await reach(
    "local_contributors_ready",
    `(() => {
      const m = ${MEASURE_CONTRIBUTORS};
      const pag = document.querySelector(".folder-contributors-pagination");
      return Boolean(m && m.rowCount === 50 && m.commitHrefs.length >= 1 && pag && !pag.hidden);
    })()`,
  );
  await d.frames(2);
  const localPage1 = await d.evaluate(`(() => ({
    rowCount: document.querySelectorAll(".folder-contributors-row").length,
    paginationHidden: document.querySelector(".folder-contributors-pagination")?.hidden ?? true,
    paginationText: document.querySelector(".folder-contributors-pagination-count")?.textContent?.trim() ?? null,
  }))()`);
  assert.equal(localPage1.rowCount, 50, `expected 50 rows on page 1, got ${localPage1.rowCount}`);
  assert.equal(
    localPage1.paginationHidden,
    false,
    "Load more row must be visible on live Layer 1 page 1",
  );
  assert.equal(localPage1.paginationText, "Showing 50 of 54 contributors");

  let localPagination = null;
  await within("local_load_more", budgets.interact, async () => {
    await d.evaluate(`(() => {
      const pane = document.getElementById("preview-pane");
      if (pane) {
        pane.scrollTop = pane.scrollHeight;
      }
    })()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const rows = document.querySelectorAll(".folder-contributors-row").length;
          const pag = document.querySelector(".folder-contributors-pagination");
          return rows === 54 && Boolean(pag?.hidden);
        })()`,
        budgets.interact * 1000,
      ),
      "scrolling to bottom did not auto-fetch page 2 from live Layer 1 /api/git/contributors",
    );
    await d.frames(2);
    const afterCursorFetched = recordedUrls.some(
      (u) =>
        u.startsWith(localGitBase) && u.includes("/api/git/contributors") && u.includes("after="),
    );
    assert.ok(
      afterCursorFetched,
      "expected Load more to fetch /api/git/contributors with after= cursor",
    );
    localPagination = {
      page1Count: localPage1.rowCount,
      page2Count: await d.evaluate(`document.querySelectorAll(".folder-contributors-row").length`),
      paginationTextBefore: localPage1.paginationText,
      paginationHiddenAfter: await d.evaluate(
        `document.querySelector(".folder-contributors-pagination")?.hidden ?? false`,
      ),
      afterCursorFetched,
    };
  });

  const localMeasured = await d.evaluate(MEASURE_CONTRIBUTORS);
  assert.equal(localMeasured.noticeCount, 0, "local-only Contributors should render zero notices");
  assert.ok(
    localMeasured.maxLeftDelta <= TOLERANCE_PX && localMeasured.maxWidthDelta <= TOLERANCE_PX,
    `local-only sparkline alignment drifted (${localMeasured.maxLeftDelta}, ${localMeasured.maxWidthDelta})`,
  );
  const localGithubCalls = recordedUrls.filter(
    (u) => u.startsWith(localGitBase) && u.includes("/api/plugin/github/"),
  );
  assert.deepEqual(
    localGithubCalls,
    [],
    `local-only Git repo made unexpected GitHub calls: ${JSON.stringify(localGithubCalls)}`,
  );

  // ── 7. Plain folder (`/view/`): NOT offered & ZERO contributors assets/APIs ──
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload local Git page",
  );
  recordedUrls.length = 0;
  await within("plain_nav", budgets.nav, () => navigate(`${plainFolderBase}/view/`));
  await reach(
    "plain_ready",
    `(() => {
      const shown = ${COMMITTED_VIEW};
      return Boolean(
        shown &&
        shown.tab.dataset.tab === "overview" &&
        shown.view.querySelector(".file-type-summary-details-toggle")
      );
    })()`,
  );
  await d.frames(2);
  const plainTabs = await d.evaluate(
    `[...document.querySelectorAll('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn')].map((b) => b.dataset.tab)`,
  );
  assert.equal(
    plainTabs.includes("contributors"),
    false,
    `Contributors tab must NOT be offered on plain folder: ${JSON.stringify(plainTabs)}`,
  );
  const plainContribReqs = recordedUrls.filter((u) =>
    /contributors-view\.js|contributors-model\.js|contributors\.css|\/api\/git\/contributors|\/api\/plugin\/github\/contributors/i.test(
      u,
    ),
  );
  assert.deepEqual(
    plainContribReqs,
    [],
    `plain folder made unexpected contributors asset/API requests: ${JSON.stringify(plainContribReqs)}`,
  );

  report.lightAlignment = {
    bucketCount: light.bucketCount,
    maxLeftDelta: light.maxLeftDelta,
    maxWidthDelta: light.maxWidthDelta,
    paneOverflowPx: light.paneOverflowPx,
  };
  report.darkAlignment = {
    maxLeftDelta: dark.maxLeftDelta,
    maxWidthDelta: dark.maxWidthDelta,
    paneOverflowPx: dark.paneOverflowPx,
  };
  report.avatarPreserved = avatarPreserved;
  report.directHashTab = directHashTab;
  report.subfolderTabs = subfolderTabs;
  report.plainTabs = plainTabs;
  report.localPagination = localPagination;
  report.localRowCount = localMeasured.rowCount;
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
} catch (error) {
  failure = error;
} finally {
  try {
    await within("closed", budgets.closed, () => browser.close());
  } catch (error) {
    if (!failure) {
      failure = error;
    }
  }
}

if (failure) {
  throw failure;
}
