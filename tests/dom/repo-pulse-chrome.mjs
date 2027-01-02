// Root `.view-header-standing` (RP-3 = A) and Overview two-section split (`Pulse Overview`
// and `Recent Activity`, amended RP-1) verified in real headless Chrome against live `metab`
// servers (GitHub checkout, local-only Git repository, and plain folder).
//
//   node tests/dom/repo-pulse-chrome.mjs <profile dir> <plan json>
//
// Checks in both light and dark themes:
// - Root `.view-header-standing` renders stars, forks, watchers, license, release, CI with
//   zero layout shift of `.tab-bar` and `README` before vs after async `repo-metadata` arrival.
// - `Pulse Overview` (`data-section="pulse-overview"`, `Full pulse` -> `#pulse`) and
//   `Recent Activity` (`data-section="recent-activity"`, `All activity` -> `#activity`) render
//   as sibling collapsible sections above `File Overview` and `README`, aligned to
//   `--content-padding-x` (`--folder-overview-text-inset: 0px`) / `--folder-overview-card-width`, with independent persisted
//   collapsed state across reloads.
// - Wide-band (`>= 70rem`) 15 rem right rail aligns with File Overview's legend rail and
//   clears `Recent Activity` and KPress's README TOC; narrow band stacks cleanly with zero
//   horizontal overflow.
// - Avatar `<img>` DOM identity is preserved across async projection refresh repaints.
// - Local-only Git root degrades cleanly offline with zero GitHub metadata requests; plain
//   folder hides both `repo.pulse` and `repo.recent-activity` with zero pulse, updates, or
//   metadata requests.
import assert from "node:assert/strict";
import path from "node:path";

const HERE = import.meta.dirname;
const { launchBrowser, driver } = await import(
  path.resolve(HERE, "../../explorations/performance-loop/transitions-recorder.mjs")
);

const [profileDir, planJson] = process.argv.slice(2);
if (!profileDir || !planJson) {
  throw new Error("usage: repo-pulse-chrome.mjs <profile dir> <plan json>");
}

const { githubBase, localGitBase, plainFolderBase, budgets } = JSON.parse(planJson);
const TOLERANCE_PX = 0.5;
const AVATAR_SVG_B64 = Buffer.from(
  '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="#4f6d9a"/></svg>',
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

const COMMITTED_OVERVIEW = `(() => {
  const pane = document.querySelector(".preview-pane");
  if (!pane || pane.querySelector(":scope > .preview-file-stage")) {
    return null;
  }
  const host = pane.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') ?? pane;
  const tab = host.querySelector(":scope > .tab-bar > .tab-btn.active");
  const view = host.querySelector(':scope > [data-active-view="true"]');
  return tab && view && tab.dataset.tab === view.dataset.tabContent ? { pane: host, scroller: pane, tab, view } : null;
})()`;

const MEASURE_GITHUB_LAYOUT = `(() => {
  const textX = (el) => {
    if (!el) return null;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.textContent.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP),
    });
    const text = walker.nextNode();
    if (!text) return null;
    const range = document.createRange();
    range.selectNodeContents(text);
    return range.getClientRects()[0]?.x ?? null;
  };
  const shown = ${COMMITTED_OVERVIEW};
  if (!shown) return null;
  const { pane, scroller, tab, view } = shown;
  const standing = pane.querySelector(":scope > .view-header .view-header-standing");
  const headerHeading = pane.querySelector(":scope > .view-header .view-header-heading");
  const headerDesc = pane.querySelector(":scope > .view-header .view-header-description");
  const headerHomepage = pane.querySelector(":scope > .view-header .view-header-homepage");
  const headerHomepageLink = headerHomepage?.querySelector(".view-header-homepage-link") ?? null;
  const tabBar = pane.querySelector(":scope > .tab-bar");
  const visiblePanels = [...view.querySelectorAll(":scope > .folder-overview-stack > .folder-overview-panel")].filter((p) => !p.hidden);
  const panelInfo = visiblePanels.map((p) => {
    const heading = p.querySelector(":scope > .folder-overview-panel-heading");
    const toggle = p.querySelector(":scope > .folder-overview-panel-heading > .folder-overview-panel-toggle");
    const action = p.querySelector(":scope > .folder-overview-panel-heading > .folder-overview-panel-action");
    const body = p.querySelector(":scope > .folder-overview-panel-body");
    const hRect = heading?.getBoundingClientRect();
    const bRect = body?.getBoundingClientRect();
    return {
      panelId: p.dataset.panelId ?? null,
      section: p.dataset.section ?? null,
      label: toggle?.textContent?.trim() ?? "",
      expanded: toggle?.getAttribute("aria-expanded") ?? null,
      actionLabel: action?.textContent?.trim() ?? null,
      actionHref: action?.getAttribute("href") ?? null,
      actionInsideToggle: Boolean(toggle && action && toggle.contains(action)),
      textX: textX(toggle),
      headingRight: hRect ? hRect.right : null,
      bodyHeight: bRect ? bRect.height : null,
    };
  });
  const readmeProse = view.querySelector(".folder-overview-panel-document .kpress-prose");
  const readmeCard = view.querySelector(".folder-overview-panel-document .kpress-long-text");
  const pulsePanel = view.querySelector('.folder-overview-panel[data-section="pulse-overview"]');
  const recentPanel = view.querySelector('.folder-overview-panel[data-section="recent-activity"]');
  const pulseRail = view.querySelector(".repo-pulse-body .repo-pulse-rail");
  const pulseMain = view.querySelector(".repo-pulse-body .repo-pulse-main");
  const legendRail = view.querySelector(".file-overview-body .file-type-summary-share");
  const readmeToc = view.querySelector(".folder-overview-panel-document .kpress-toc");
  const standingRect = standing?.getBoundingClientRect() ?? null;
  const headerHeadingRect = headerHeading?.getBoundingClientRect() ?? null;
  const headerDescRect =
    headerDesc && !headerDesc.hidden ? headerDesc.getBoundingClientRect() : null;
  const headerHomepageRect =
    headerHomepage && !headerHomepage.hidden ? headerHomepage.getBoundingClientRect() : null;
  const tabBarRect = tabBar?.getBoundingClientRect() ?? null;
  const readmeRect = readmeProse?.getBoundingClientRect() ?? null;
  const cardRect = readmeCard?.getBoundingClientRect() ?? null;
  const recentPanelRect = recentPanel?.getBoundingClientRect() ?? null;
  const pulseRailRect = pulseRail && !pulseRail.hidden ? pulseRail.getBoundingClientRect() : null;
  const pulseMainRect = pulseMain?.getBoundingClientRect() ?? null;
  const legendRailRect = legendRail?.getBoundingClientRect() ?? null;
  const tocRect = readmeToc?.getBoundingClientRect() ?? null;
  const starsEl = standing?.querySelector('[data-standing-counter="stars"]');
  const firstBar =
    view.querySelector(".pulse-commit-seg-add") ?? view.querySelector(".repo-pulse-spark-bar");
  const rootStyle = getComputedStyle(document.documentElement);
  return {
    theme: document.documentElement.getAttribute("data-theme") || "light",
    paneOverflowPx: scroller.scrollWidth - scroller.clientWidth,
    tabX: textX(tab),
    standingMode: standing?.getAttribute("data-standing-mode") ?? null,
    standingText: standing?.textContent?.replace(/\\s+/g, " ").trim() ?? "",
    starsTip: starsEl?.getAttribute("data-tip-text") ?? null,
    hasRelease: Boolean(standing?.querySelector(".view-header-standing-release")),
    hasCi: Boolean(standing?.querySelector("[data-standing-ci]")),
    standingHeight: standingRect ? standingRect.height : null,
    headerStandingGapPx:
      standingRect && headerHeadingRect ? standingRect.top - headerHeadingRect.bottom : null,
    headerDescriptionGapPx:
      headerDescRect && standingRect ? headerDescRect.top - standingRect.bottom : null,
    headerDescriptionHeight: headerDescRect ? headerDescRect.height : null,
    headerDescriptionLeft: headerDescRect ? headerDescRect.left : null,
    headerHomepageGapPx:
      headerHomepageRect && (headerDescRect || standingRect)
        ? headerHomepageRect.top - (headerDescRect ?? standingRect).bottom
        : null,
    headerHomepageHeight: headerHomepageRect ? headerHomepageRect.height : null,
    headerHomepageLeft: headerHomepageRect ? headerHomepageRect.left : null,
    homepageHref:
      headerHomepage && !headerHomepage.hidden
        ? (headerHomepageLink?.getAttribute("href") ?? null)
        : null,
    homepageLabel:
      headerHomepage && !headerHomepage.hidden
        ? (headerHomepageLink?.querySelector(".view-header-homepage-label")?.textContent?.trim() ??
          null)
        : null,
    homepageHasIcon: Boolean(
      headerHomepage &&
        !headerHomepage.hidden &&
        headerHomepageLink?.querySelector(".view-header-homepage-icon > svg"),
    ),
    hasRailHomepage: Boolean(pulseRail?.querySelector(".repo-pulse-homepage")),
    hasOverviewDuplicateDescription: Boolean(view.querySelector(".repo-pulse-description, .repo-pulse-about")),
    tabBarTop: tabBarRect ? tabBarRect.top : null,
    readmeTop: readmeRect ? readmeRect.top : null,
    cardLeft: cardRect ? cardRect.left : null,
    cardRight: cardRect ? cardRect.right : null,
    panels: panelInfo,
    pulseRail: pulseRailRect
      ? {
          left: pulseRailRect.left,
          right: pulseRailRect.right,
          top: pulseRailRect.top,
          bottom: pulseRailRect.bottom,
          width: pulseRailRect.width,
        }
      : null,
    pulseMainBottom: pulseMainRect ? pulseMainRect.bottom : null,
    recentPanelTop: recentPanelRect ? recentPanelRect.top : null,
    pulseHasActivityRows: Boolean(pulsePanel?.querySelector(".repo-pulse-activity-row")),
    pulseBranchRows: pulsePanel?.querySelectorAll(".repo-pulse-branch-row").length ?? 0,
    branchLayout: (() => {
      const col = pulsePanel?.querySelector(".repo-pulse-branches");
      if (!col) return null;
      const colRect = col.getBoundingClientRect();
      const rows = [...col.querySelectorAll(".repo-pulse-branch-row")].map((rowEl) => {
        const r = rowEl.getBoundingClientRect();
        const shaEl = rowEl.querySelector(".repo-pulse-cue-meta");
        const ageEl = rowEl.querySelector(".repo-pulse-cue-age");
        const shaRect = shaEl?.getBoundingClientRect() ?? null;
        const ageRect = ageEl?.getBoundingClientRect() ?? null;
        const directGitRef = [...rowEl.children].some((c) => c.classList.contains("git-ref"));
        const wrappedTag = Boolean(rowEl.querySelector(".repo-pulse-branch-tag > .git-ref"));
        return {
          name: rowEl.querySelector(".git-ref-label")?.textContent?.trim() ?? "",
          right: r.right,
          overflowPx: Math.max(0, r.right - colRect.right),
          shaLeft: shaRect ? shaRect.left : null,
          ageRight: ageRect ? ageRect.right : null,
          directGitRef,
          wrappedTag,
        };
      });
      const shaLefts = rows.map((r) => r.shaLeft).filter((v) => typeof v === "number");
      const ageRights = rows.map((r) => r.ageRight).filter((v) => typeof v === "number");
      return {
        colRight: colRect.right,
        rows,
        directGitRefChildCount: rows.filter((r) => r.directGitRef).length,
        allWrapped: rows.length > 0 && rows.every((r) => r.wrappedTag),
        maxOverflowPx: rows.length > 0 ? Math.max(...rows.map((r) => r.overflowPx)) : 0,
        maxShaLeftDelta: shaLefts.length >= 2 ? Math.max(...shaLefts) - Math.min(...shaLefts) : 0,
        maxAgeRightDelta:
          ageRights.length >= 2 ? Math.max(...ageRights) - Math.min(...ageRights) : 0,
      };
    })(),
    pulseReleaseRows: pulsePanel?.querySelectorAll(".repo-pulse-release-row").length ?? 0,
    railReleases: (() => {
      const group = pulseRail?.querySelector(".repo-pulse-rail-releases");
      if (!group) return null;
      const rows = [...group.querySelectorAll(".repo-pulse-rail-release-link")].map((linkEl) => {
        const r = linkEl.getBoundingClientRect();
        const ageEl = linkEl.querySelector(".repo-pulse-rail-release-age > span");
        return {
          tag: linkEl.querySelector(".git-ref-label")?.textContent?.trim() ?? "",
          href: linkEl.getAttribute("href"),
          rowTip: linkEl.getAttribute("data-tip-text"),
          ageText: ageEl?.textContent?.trim() ?? "",
          ageTip: ageEl?.getAttribute("data-tip-text") ?? null,
          left: r.left,
          right: r.right,
          width: r.width,
        };
      });
      return {
        headingText:
          group.querySelector(".repo-pulse-rail-label")?.textContent?.replace(/\\s+/g, " ").trim() ??
          "",
        allReleasesHref:
          group.querySelector(".repo-pulse-all-releases")?.getAttribute("href") ?? null,
        rows,
      };
    })(),
    contributorTracks: (() => {
      const rows = [...view.querySelectorAll(".repo-pulse-contributor-row")].map((rowEl) => {
        const track = rowEl.querySelector(".pulse-digest-share-track");
        const rect = track?.getBoundingClientRect();
        return {
          commitsText: rowEl.querySelector(".repo-pulse-contributor-commits")?.textContent?.trim() ?? "",
          ageText: rowEl.querySelector(".repo-pulse-contributor-age")?.textContent?.trim() ?? "",
          left: rect ? rect.left : null,
          right: rect ? rect.right : null,
          width: rect ? rect.width : null,
        };
      });
      const lefts = rows.map((r) => r.left).filter((v) => typeof v === "number");
      const rights = rows.map((r) => r.right).filter((v) => typeof v === "number");
      return {
        rows,
        maxLeftDelta: lefts.length >= 2 ? Math.max(...lefts) - Math.min(...lefts) : 0,
        maxRightDelta: rights.length >= 2 ? Math.max(...rights) - Math.min(...rights) : 0,
        distinctCommitTexts: [...new Set(rows.map((r) => r.commitsText).filter(Boolean))],
        distinctAgeTexts: [...new Set(rows.map((r) => r.ageText).filter(Boolean))],
      };
    })(),
    legendRail: legendRailRect
      ? {
          left: legendRailRect.left,
          right: legendRailRect.right,
          top: legendRailRect.top,
          bottom: legendRailRect.bottom,
          width: legendRailRect.width,
        }
      : null,
    tocRail: tocRect
      ? {
          left: tocRect.left,
          top: tocRect.top,
          bottom: tocRect.bottom,
          width: tocRect.width,
        }
      : null,
    sparklineBars: view.querySelectorAll(".repo-pulse-spark-bar").length,
    stackedCommitBars: view.querySelectorAll(".pulse-commit-bar-slot").length,
    stackedAddSegs: view.querySelectorAll(".pulse-commit-seg-add").length,
    compactCommitHeader: (() => {
      const header = view.querySelector(".pulse-commit-header--compact");
      if (!header) return null;
      const caption = header.querySelector(":scope > .pulse-timeline-caption");
      const legend = header.querySelector(":scope > .pulse-commit-legend");
      const legendItem = legend?.querySelector(".pulse-commit-legend-item") ?? null;
      const swatch = legendItem?.querySelector(".pulse-commit-swatch") ?? null;
      const textBottom = (el) => {
        if (!el) return null;
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
          acceptNode: (n) =>
            n.textContent.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
        });
        const text = walker.nextNode();
        if (!text) return null;
        const range = document.createRange();
        range.selectNodeContents(text);
        return range.getClientRects()[0]?.bottom ?? null;
      };
      const hRect = header.getBoundingClientRect();
      const cRect = caption?.getBoundingClientRect() ?? null;
      const swatchStyle = swatch ? getComputedStyle(swatch) : null;
      const legendVisible = legend ? getComputedStyle(legend).display !== "none" : false;
      return {
        headerHeight: hRect.height,
        captionHeight: cRect ? cRect.height : null,
        captionTopDelta: cRect ? cRect.top - hRect.top : null,
        captionTextBottom: textBottom(caption),
        legendVisible,
        legendTextBottom: legendVisible ? textBottom(legendItem) : null,
        swatchWidth: swatchStyle?.width ?? null,
        swatchHeight: swatchStyle?.height ?? null,
        swatchRadius: swatchStyle?.borderRadius ?? null,
      };
    })(),
    cadenceCaption: view.querySelector(".repo-pulse-cadence-caption")?.textContent?.trim() ?? null,
    visibleAxisTicks: [...view.querySelectorAll(".repo-pulse-axis-labels .pulse-timeline-tick")]
      .filter((el) => getComputedStyle(el).display !== "none")
      .map((el) => {
        const r = el.getBoundingClientRect();
        return { text: el.textContent?.trim() ?? "", left: r.left, right: r.right };
      }),
    contributorRows: view.querySelectorAll(".repo-pulse-contributor-row").length,
    recentRows: view.querySelectorAll(".repo-pulse-activity-row").length,
    topicChips: headerDesc
      ? headerDesc.querySelectorAll(".view-header-topic").length
      : 0,
    topicMoreText:
      headerDesc?.querySelector(".view-header-topic-more")?.textContent?.trim() ?? null,
    hasRailTopics: Boolean(pulseRail?.querySelector(".repo-pulse-topic, .repo-pulse-topics")),
    topicsBesideDescription: (() => {
      const descText = headerDesc?.querySelector(".view-header-description-text");
      const topicsWrap = headerDesc?.querySelector(".view-header-topics");
      if (!descText || !topicsWrap) return false;
      const tr = descText.getBoundingClientRect();
      const pr = topicsWrap.getBoundingClientRect();
      return pr.left >= tr.right - 0.5 && Math.abs(pr.top - tr.top) <= 8;
    })(),
    descriptionText:
      headerDesc && !headerDesc.hidden
        ? (headerDesc.querySelector(".view-header-description-text")?.textContent?.trim() ??
          headerDesc.textContent?.trim() ??
          null)
        : null,
    colors: {
      bg: getComputedStyle(document.body).backgroundColor,
      text: getComputedStyle(document.body).color,
      barBg: firstBar ? getComputedStyle(firstBar).backgroundColor : null,
      remPx: Number.parseFloat(rootStyle.fontSize),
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

function reach(name, expression) {
  return within(name, budgets[name], async (message) => {
    const ok = await d.waitFor(expression, Math.max(1000, (budgets[name] - 2) * 1000));
    if (!ok) {
      const diag = await d
        .evaluate(`(() => ({
          url: location.href,
          hasStage: Boolean(document.querySelector(".preview-pane > .preview-file-stage")),
          standingMode: document.querySelector(".view-header-standing")?.getAttribute("data-standing-mode") ?? null,
          standingHtml: document.querySelector(".view-header-standing")?.innerHTML?.slice(0, 120) ?? null,
          repoCtx: window.METABROWSER_REPOSITORY_CONTEXT ?? null,
          contributors: document.querySelectorAll(".repo-pulse-contributor-row").length,
          hasLegend: Boolean(document.querySelector(".file-overview-body .file-type-summary-legend-item")),
          hasToc: Boolean(document.querySelector(".folder-overview-panel-document .kpress-toc")),
          hasDesc: Boolean(
            document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .view-header-description:not([hidden])')
              ?.textContent?.trim(),
          ),
          hasTopic: Boolean(
            document.querySelector(".preview-pane > .view-header .view-header-description .view-header-topic"),
          ),
          panels: [...document.querySelectorAll(".folder-overview-panel")].map((p) => ({
            hidden: p.hidden,
            label: p.querySelector(".folder-overview-panel-toggle")?.textContent?.trim() ?? null,
          })),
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
    recordedUrls.push(params.request.url);
  });

  // Intercept `repo-metadata-refresh` on the first GitHub load so we capture exact layout
  // BEFORE async standing arrives, fulfill avatars locally, and optionally augment `/api/git/pulse`
  // during the dedicated avatar image preservation check.
  let holdMetadataPost = true;
  /** @type {string[]} */
  const heldPostRequestIds = [];
  let augmentPulseWithAvatar = false;
  let avatarPulseRevision = 0;
  let mockUpdatesHighlights = false;
  let mockUpdatesCommentCount = 4;
  let mockUpdatesRevision = 0;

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
      if (url.includes("/api/plugin/github/repo-metadata-refresh") && holdMetadataPost) {
        heldPostRequestIds.push(params.requestId);
        return;
      }
      if (url.includes("/api/updates") && mockUpdatesHighlights && !params.responseStatusCode) {
        mockUpdatesRevision += 1;
        const nowEpoch = Math.floor(Date.now() / 1000);
        const isoAgo = (secs) =>
          new Date((nowEpoch - secs) * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
        const payload = {
          is_repo: true,
          generation: `p3-chrome-${mockUpdatesRevision}`,
          window: "30d",
          scope: "default",
          grouped: true,
          anchored_now: nowEpoch,
          next_after: null,
          complete: true,
          truncated: false,
          sources: [],
          counts_by_kind: {},
          raw_counts_by_kind: {},
          bucket: null,
          rows: [
            {
              type: "event",
              id: "ref/refs/heads/noise/branch-created@1",
              kind: "branch-created",
              tier: 3,
              verb: "created branch",
              title: "noise/branch-created",
              href: "/view/",
              updated_at: isoAgo(120),
              subject: { type: "ref", id: "refs/heads/noise/branch-created" },
              detail: { branch: "noise/branch-created" },
            },
            {
              type: "event",
              id: "pull-stack/12/stack-merged@2",
              kind: "stack-merged",
              tier: 1,
              verb: "landed stack",
              title: "Stack #12 · Unified repository events model",
              href: "/stack/12",
              updated_at: isoAgo(300),
              actor: {
                name: "Alice",
                login: "octo-alice",
                avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
              },
              subject: { type: "pull-stack", id: "12" },
              associated_count: 15,
              detail: { stack_number: 12, base_ref: "trunk", pr_count: 5, comments_count: 6 },
            },
            {
              type: "event",
              id: "pull-request/42/merged@3",
              kind: "merged",
              tier: 1,
              verb: "merged",
              title:
                "Enclose wrapped button text and preserve optical centerline across narrow and wide reading columns with single-line ellipsis truncation",
              href: "/pull/42",
              updated_at: isoAgo(600),
              actor: {
                name: "Alice",
                login: "octo-alice",
                avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
              },
              subject: { type: "pull-request", id: "42" },
              associated_count: 2,
              detail: { number: 42, base_ref: "trunk", comments_count: mockUpdatesCommentCount },
            },
            {
              type: "event",
              id: "ref/refs/heads/noise/branch-deleted@4",
              kind: "branch-deleted",
              tier: 3,
              verb: "deleted branch",
              title: "noise/branch-deleted",
              href: "/view/",
              updated_at: isoAgo(720),
              subject: { type: "ref", id: "refs/heads/noise/branch-deleted" },
              detail: { branch: "noise/branch-deleted" },
            },
            {
              type: "event",
              id: "pull-request/43/opened@5",
              kind: "opened",
              tier: 1,
              verb: "opened",
              title: "Follow-up polish with zero comments",
              href: "/pull/43",
              updated_at: isoAgo(900),
              actor: { name: "Bob", login: "bob", avatar_url: null },
              subject: { type: "pull-request", id: "43" },
              detail: { number: 43, comments_count: 0 },
            },
            {
              type: "event",
              id: "release/RE_2/release@6",
              kind: "release",
              tier: 1,
              verb: "published release",
              title: "Demo 1.2.0",
              href: "/view/#pulse-releases",
              updated_at: isoAgo(1200),
              actor: { name: "Alice", login: "octo-alice", avatar_url: null },
              subject: { type: "release", id: "RE_2" },
              associated_count: 1,
              detail: { tag_name: "v1.2.0", is_prerelease: false },
            },
          ],
        };
        await cdp.send("Fetch.fulfillRequest", {
          requestId: params.requestId,
          responseCode: 200,
          responseHeaders: [
            { name: "content-type", value: "application/json" },
            { name: "cache-control", value: "no-store" },
          ],
          body: Buffer.from(JSON.stringify(payload), "utf8").toString("base64"),
        });
        return;
      }
      if (url.includes("/api/git/pulse?") && augmentPulseWithAvatar && params.responseStatusCode) {
        const bodyRes = await cdp.send("Fetch.getResponseBody", {
          requestId: params.requestId,
        });
        const raw = bodyRes.base64Encoded
          ? Buffer.from(bodyRes.body, "base64").toString("utf8")
          : bodyRes.body;
        const parsed = JSON.parse(raw);
        avatarPulseRevision += 1;
        parsed.generation = `avatar-check-${avatarPulseRevision}`;
        if (parsed.totals && typeof parsed.totals.commits_default === "number") {
          parsed.totals.commits_default += avatarPulseRevision;
        }
        if (Array.isArray(parsed.top_contributors) && parsed.top_contributors.length > 0) {
          parsed.top_contributors[0].actor = {
            ...parsed.top_contributors[0].actor,
            avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
          };
          parsed.top_contributors[0].commits =
            (parsed.top_contributors[0].commits || 1) + avatarPulseRevision;
        }
        await cdp.send("Fetch.fulfillRequest", {
          requestId: params.requestId,
          responseCode: params.responseStatusCode,
          responseHeaders: (params.responseHeaders || []).filter(
            (h) => !/^content-(length|encoding)$/i.test(h.name),
          ),
          body: Buffer.from(JSON.stringify(parsed), "utf8").toString("base64"),
        });
        return;
      }
      if (params.responseStatusCode) {
        await cdp.send("Fetch.continueResponse", { requestId: params.requestId });
      } else {
        await cdp.send("Fetch.continueRequest", { requestId: params.requestId });
      }
    } catch {
      // Ignore requests abandoned on navigation.
    }
  });

  await cdp.send("Fetch.enable", {
    patterns: [
      { urlPattern: "https://avatars.githubusercontent.com/*", requestStage: "Request" },
      { urlPattern: "*/api/plugin/github/repo-metadata-refresh*", requestStage: "Request" },
      { urlPattern: "*/api/updates*", requestStage: "Request" },
      { urlPattern: "*/api/git/pulse*", requestStage: "Response" },
    ],
  });

  // ── 1. GitHub checkout root: cold paint -> async standing arrival (zero shift) ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await within("github_nav", budgets.nav, () => navigate(`${githubBase}/view/`));
  await reach(
    "github_before_standing",
    `(() => {
      const shown = ${COMMITTED_OVERVIEW};
      if (!shown) return false;
      const standing = shown.pane.querySelector(":scope > .view-header .view-header-standing");
      const hasStanding = Boolean(standing && standing.getAttribute("data-standing-mode") === "pending");
      const hasPulseReady = shown.view.querySelectorAll(".repo-pulse-contributor-row").length >= 4;
      const hasLegend = Boolean(shown.view.querySelector(".file-overview-body .file-type-summary-legend-item"));
      const hasToc = Boolean(shown.view.querySelector(".folder-overview-panel-document .kpress-toc"));
      return hasStanding && hasPulseReady && hasLegend && hasToc;
    })()`,
  );
  await d.evaluate("document.fonts.ready");
  await d.frames(2);
  const beforeStanding = await d.evaluate(MEASURE_GITHUB_LAYOUT);
  assert.ok(beforeStanding, "failed to measure GitHub layout before standing arrival");

  // Release held background refresh POST and wait for live standing + rail settlement.
  holdMetadataPost = false;
  for (const id of heldPostRequestIds.splice(0)) {
    await cdp.send("Fetch.continueRequest", { requestId: id });
  }
  await reach(
    "github_after_standing",
    `(() => {
      const shown = ${COMMITTED_OVERVIEW};
      if (!shown) return false;
      const standing = shown.pane.querySelector(":scope > .view-header .view-header-standing");
      const ready = standing?.getAttribute("data-standing-mode") === "ready";
      const desc = shown.pane.querySelector(":scope > .view-header .view-header-description");
      const hasDesc = Boolean(
        desc && !desc.hidden && desc.querySelector(".view-header-description-text")?.textContent?.trim(),
      );
      const hasTopics = Boolean(desc && !desc.hidden && desc.querySelector(".view-header-topic"));
      const hasRail = Boolean(
        shown.view.querySelector(".repo-pulse-rail:not([hidden]) .repo-pulse-rail-releases"),
      );
      return Boolean(ready && hasDesc && hasTopics && hasRail);
    })()`,
  );
  await d.frames(2);
  const afterLight = await d.evaluate(MEASURE_GITHUB_LAYOUT);
  assert.ok(afterLight, "failed to measure GitHub layout after standing arrival");

  // Layout stability assertions on standing arrival: standing height stays fixed, the
  // tab bar moves only by the optional homepage row when a repository carries one (0 px
  // on cached reloads), and Overview panels + README do not shift relative to the tab bar.
  assert.ok(
    Math.abs(afterLight.standingHeight - beforeStanding.standingHeight) <= TOLERANCE_PX,
    `standing height shifted: ${beforeStanding.standingHeight} -> ${afterLight.standingHeight}`,
  );
  const expectedHomepageDelta =
    afterLight.headerHomepageHeight !== null && afterLight.headerHomepageGapPx !== null
      ? afterLight.headerHomepageGapPx + afterLight.headerHomepageHeight
      : 0;
  assert.ok(
    Math.abs(afterLight.tabBarTop - beforeStanding.tabBarTop - expectedHomepageDelta) <=
      TOLERANCE_PX,
    `tab bar shifted unexpectedly on standing arrival: ${beforeStanding.tabBarTop} -> ${afterLight.tabBarTop} (expected delta ${expectedHomepageDelta})`,
  );
  assert.ok(
    Math.abs(
      afterLight.readmeTop -
        afterLight.tabBarTop -
        (beforeStanding.readmeTop - beforeStanding.tabBarTop),
    ) <= TOLERANCE_PX,
    `README shifted relative to tab bar on standing arrival: ${beforeStanding.readmeTop - beforeStanding.tabBarTop} -> ${afterLight.readmeTop - afterLight.tabBarTop}`,
  );
  const recreatedOverviewLoading = await d.evaluate(`window.__recreatedLoading ?? 0`);
  assert.equal(
    recreatedOverviewLoading,
    0,
    `Overview recreated loading nodes ${recreatedOverviewLoading} time(s)`,
  );

  // Standing content checks.
  for (const token of ["Public", "12.4k", "342", "1.1k", "MIT"]) {
    assert.ok(
      afterLight.standingText.includes(token),
      `expected standing text to contain ${token}, got: ${afterLight.standingText}`,
    );
  }
  assert.equal(afterLight.standingText.includes("v1.2.0"), false);
  assert.equal(afterLight.standingText.includes("Passing"), false);
  assert.equal(afterLight.hasRelease, false);
  assert.equal(afterLight.hasCi, false);
  assert.equal(afterLight.starsTip, "12,400 stars");
  assert.equal(
    afterLight.hasOverviewDuplicateDescription,
    false,
    "Overview Repo Summary must not duplicate the repository description",
  );
  assert.ok(
    afterLight.descriptionText && afterLight.descriptionText.length > 0,
    `expected root view-header description, got: ${afterLight.descriptionText}`,
  );
  assert.ok(
    Math.abs(afterLight.headerDescriptionGapPx - afterLight.headerStandingGapPx) <= 1.0,
    `header description gap (${afterLight.headerDescriptionGapPx}) must match standing gap (${afterLight.headerStandingGapPx})`,
  );
  assert.equal(
    afterLight.hasRailHomepage,
    false,
    "Pulse right rail must not render the homepage URL above Releases",
  );
  assert.equal(afterLight.homepageHref, "https://example.com/demo");
  assert.equal(afterLight.homepageLabel, "example.com/demo");
  assert.equal(
    afterLight.homepageHasIcon,
    true,
    "root view-header homepage link must include a link SVG icon",
  );
  assert.ok(
    Math.abs(afterLight.headerHomepageGapPx - afterLight.headerStandingGapPx) <= 1.0,
    `header homepage gap (${afterLight.headerHomepageGapPx}) must match standing gap (${afterLight.headerStandingGapPx})`,
  );
  assert.ok(
    Math.abs(afterLight.headerHomepageLeft - afterLight.headerDescriptionLeft) <= 1.0,
    `header homepage left (${afterLight.headerHomepageLeft}) must align with description (${afterLight.headerDescriptionLeft})`,
  );

  // Panel ordering (amended RP-1), sibling sections, heading actions, default expansion, and alignment.
  assert.deepEqual(
    afterLight.panels.map((p) => p.label),
    ["Repo Summary", "Recent Activity", "Files Summary", "README"],
  );
  assert.deepEqual(
    afterLight.panels.map((p) => p.section),
    ["pulse-overview", "recent-activity", null, null],
  );
  assert.equal(afterLight.panels[0].actionLabel, "Full pulse");
  assert.equal(afterLight.panels[0].actionHref, "/view/#pulse");
  assert.equal(afterLight.panels[0].actionInsideToggle, false);
  assert.equal(afterLight.panels[1].actionLabel, "All activity");
  assert.equal(afterLight.panels[1].actionHref, "/view/#activity");
  assert.equal(afterLight.panels[1].actionInsideToggle, false);
  assert.equal(afterLight.panels[0].expanded, "true");
  assert.equal(afterLight.panels[1].expanded, "true");
  assert.equal(afterLight.panels[2].expanded, "true");
  assert.ok(afterLight.panels[0].bodyHeight > 80);
  assert.ok(afterLight.panels[1].bodyHeight > 80);
  assert.ok(afterLight.panels[2].bodyHeight > 80);
  assert.equal(
    afterLight.pulseHasActivityRows,
    false,
    "Pulse Overview must not render recent activity rows",
  );
  assert.equal(
    afterLight.pulseBranchRows,
    3,
    `expected clean Branches column with 3 active branches, got ${afterLight.pulseBranchRows}`,
  );
  const longBranchName = "feature/very-long-repository-pulse-branch-name-for-ellipsis-check";
  const assertBranchSubgridLayout = (snapshot, label) => {
    assert.ok(snapshot.branchLayout, `${label}: missing branchLayout`);
    assert.equal(snapshot.branchLayout.rows.length, 3, `${label}: expected 3 branch rows`);
    assert.ok(
      snapshot.branchLayout.rows.some((r) => r.name === longBranchName),
      `${label}: missing long branch ${longBranchName}: ${JSON.stringify(snapshot.branchLayout.rows)}`,
    );
    assert.equal(
      snapshot.branchLayout.directGitRefChildCount,
      0,
      `${label}: .git-ref must be wrapped in .repo-pulse-branch-tag, never a direct a > .git-ref child`,
    );
    assert.equal(
      snapshot.branchLayout.allWrapped,
      true,
      `${label}: every branch chip must sit in .repo-pulse-branch-tag`,
    );
    assert.ok(
      snapshot.branchLayout.maxOverflowPx <= 1.0,
      `${label}: long branch row overflowed column by ${snapshot.branchLayout.maxOverflowPx}px: ${JSON.stringify(snapshot.branchLayout)}`,
    );
    assert.ok(
      snapshot.branchLayout.maxShaLeftDelta <= TOLERANCE_PX,
      `${label}: branch SHA column drifted by ${snapshot.branchLayout.maxShaLeftDelta}px`,
    );
    assert.ok(
      snapshot.branchLayout.maxAgeRightDelta <= TOLERANCE_PX,
      `${label}: branch age column drifted by ${snapshot.branchLayout.maxAgeRightDelta}px`,
    );
  };
  assertBranchSubgridLayout(afterLight, "wide light");
  assert.equal(
    afterLight.pulseReleaseRows,
    0,
    "digestEl must not duplicate a Releases column beside the right rail",
  );
  assert.ok(afterLight.railReleases, "expected Releases list in Pulse right rail");
  assert.ok(
    afterLight.railReleases.headingText.includes("7"),
    `expected Releases rail tally 7, got: ${afterLight.railReleases.headingText}`,
  );
  assert.equal(afterLight.railReleases.allReleasesHref, "/view/#pulse-releases");
  const expectedRailReleaseTags = ["v1.2.0", "v1.1.0", "v1.0.0", "v0.9.0-rc.1"];
  assert.ok(
    afterLight.railReleases.headingText.includes("Releases") &&
      !afterLight.railReleases.headingText.includes("Recent Releases") &&
      afterLight.railReleases.headingText.includes("Total"),
    `expected Releases Total heading, got: ${afterLight.railReleases.headingText}`,
  );
  const assertHeadingActionRowsNeverCollide = async (label, { stressRailTallies = false } = {}) => {
    const rows = await d.evaluate(`(() => {
      const textBounds = (el) => {
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
          acceptNode: (n) =>
            n.textContent.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
        });
        let left = Infinity;
        let right = -Infinity;
        let top = Infinity;
        let bottom = -Infinity;
        let node = walker.nextNode();
        while (node) {
          const range = document.createRange();
          range.selectNodeContents(node);
          for (const rect of range.getClientRects()) {
            if (rect.width === 0 && rect.height === 0) continue;
            if (rect.left < left) left = rect.left;
            if (rect.right > right) right = rect.right;
            if (rect.top < top) top = rect.top;
            if (rect.bottom > bottom) bottom = rect.bottom;
          }
          node = walker.nextNode();
        }
        return Number.isFinite(right) ? { left, right, top, bottom } : null;
      };
      const measurePair = (name, container, heading, action) => {
        const cr = container.getBoundingClientRect();
        const ar = action.getBoundingClientRect();
        const tb = textBounds(heading);
        return {
          name,
          headText: heading.textContent?.replace(/\\s+/g, " ").trim() ?? "",
          actionText: action.textContent?.trim() ?? "",
          containerRight: cr.right,
          textRight: tb ? tb.right : -Infinity,
          textBottom: tb ? tb.bottom : -Infinity,
          actionLeft: ar.left,
          actionRight: ar.right,
          actionTop: ar.top,
          actionTruncatedPx: action.scrollWidth - action.clientWidth,
        };
      };
      const out = [];
      for (const row of document.querySelectorAll(".section-heading-row")) {
        if (row.closest("[hidden]")) continue;
        const heading = row.querySelector(":scope > .section-heading");
        const action = row.querySelector(":scope > a, :scope > button");
        if (heading && action) {
          out.push(measurePair(row.className, row, heading, action));
        }
      }
      for (const panelHead of document.querySelectorAll(".folder-overview-panel-heading")) {
        if (panelHead.closest("[hidden]")) continue;
        const toggle = panelHead.querySelector(
          ":scope > .folder-overview-panel-toggle, :scope > .folder-overview-panel-label",
        );
        const action = panelHead.querySelector(":scope > .folder-overview-panel-action");
        if (toggle && action) {
          out.push(measurePair(panelHead.className, panelHead, toggle, action));
        }
      }
      if (${JSON.stringify(stressRailTallies)}) {
        const railHead = document.querySelector(".repo-pulse-rail-releases-head");
        const railHeading = railHead?.querySelector(".repo-pulse-rail-label");
        const railAction = railHead?.querySelector(".repo-pulse-all-releases");
        const figure = railHeading?.querySelector(".heading-tally-figure");
        if (railHead && railHeading && railAction && figure) {
          const original = figure.textContent;
          for (const sample of ["10", "1,234"]) {
            figure.textContent = sample;
            out.push(measurePair(\`rail-releases-\${sample}\`, railHead, railHeading, railAction));
          }
          figure.textContent = original;
        }
      }
      return out;
    })()`);
    assert.ok(rows.length >= 5, `${label}: expected >= 5 heading-action rows, got ${rows.length}`);
    for (const row of rows) {
      assert.ok(
        row.textRight <= row.containerRight + 1.0,
        `${label} (${row.name}): heading text overflowed container (${row.textRight} > ${row.containerRight})`,
      );
      assert.ok(
        row.actionRight <= row.containerRight + 1.0,
        `${label} (${row.name}): action link overflowed container (${row.actionRight} > ${row.containerRight})`,
      );
      assert.ok(
        row.actionTruncatedPx <= 1.0,
        `${label} (${row.name}): action link "${row.actionText}" truncated by ${row.actionTruncatedPx}px`,
      );
      const clearHorizontally = row.textRight + 4 <= row.actionLeft;
      const wrappedCleanly = row.textBottom <= row.actionTop + 1.0;
      assert.ok(
        clearHorizontally || wrappedCleanly,
        `${label} (${row.name}): heading "${row.headText}" collided with action "${row.actionText}": ${JSON.stringify(row)}`,
      );
    }
  };
  await assertHeadingActionRowsNeverCollide("wide light", { stressRailTallies: true });
  const branchesHeadingText = await d.evaluate(
    `document.querySelector(".repo-pulse-branches .repo-pulse-col-heading")?.textContent?.replace(/\\s+/g, " ").trim() ?? ""`,
  );
  assert.ok(
    branchesHeadingText.includes("Recent Branches") && branchesHeadingText.includes("Total"),
    `expected Recent Branches Total heading, got: ${branchesHeadingText}`,
  );
  assert.deepEqual(
    afterLight.railReleases.rows.map((r) => r.tag),
    expectedRailReleaseTags,
    `expected 4 non-draft rail releases, got ${JSON.stringify(afterLight.railReleases.rows)}`,
  );
  for (const relRow of afterLight.railReleases.rows) {
    assert.equal(relRow.href, "/view/#pulse-releases");
    assert.ok(relRow.ageText.length > 0, `release ${relRow.tag} missing visible age`);
    assert.ok(relRow.ageTip, `release ${relRow.tag} missing exact timestamp tooltip`);
    assert.ok(
      relRow.right <= afterLight.pulseRail.right + 1.0,
      `release ${relRow.tag} overflowed right rail (${relRow.right} > ${afterLight.pulseRail.right})`,
    );
  }
  assert.equal(afterLight.railReleases.rows[0].rowTip, "Demo 1.2.0");
  assert.equal(afterLight.railReleases.rows[2].rowTip, null);
  assert.equal(afterLight.railReleases.rows[3].rowTip, "Release Candidate 1 (Pre-release)");

  // Contributor share-bar vertical alignment invariant (`mb-rq3c`) across differing commit
  // digit counts (12 / 3 / 1) and relative age label widths.
  assert.equal(afterLight.contributorTracks.rows.length, 4);
  assert.ok(
    afterLight.contributorTracks.distinctCommitTexts.includes("12") &&
      afterLight.contributorTracks.distinctCommitTexts.includes("1"),
    `expected multi-digit and single-digit commit counts, got ${JSON.stringify(afterLight.contributorTracks.distinctCommitTexts)}`,
  );
  assert.ok(
    afterLight.contributorTracks.distinctAgeTexts.length >= 3,
    `expected distinct contributor age labels, got ${JSON.stringify(afterLight.contributorTracks.distinctAgeTexts)}`,
  );
  assert.ok(
    afterLight.contributorTracks.maxLeftDelta <= TOLERANCE_PX,
    `wide contributor share bars drifted horizontally (left delta=${afterLight.contributorTracks.maxLeftDelta}px): ${JSON.stringify(afterLight.contributorTracks.rows)}`,
  );
  assert.ok(
    afterLight.contributorTracks.maxRightDelta <= TOLERANCE_PX,
    `wide contributor share bars drifted horizontally (right delta=${afterLight.contributorTracks.maxRightDelta}px): ${JSON.stringify(afterLight.contributorTracks.rows)}`,
  );
  assert.ok(afterLight.recentRows >= 1, "expected recent activity rows in Recent Activity panel");
  for (const panel of afterLight.panels) {
    assert.ok(
      Math.abs(panel.textX - afterLight.cardLeft) <= TOLERANCE_PX,
      `${panel.label} textX ${panel.textX} drifted from cardLeft ${afterLight.cardLeft}`,
    );
    assert.ok(
      Math.abs(panel.headingRight - afterLight.cardRight) <= TOLERANCE_PX,
      `${panel.label} headingRight ${panel.headingRight} drifted from cardRight ${afterLight.cardRight}`,
    );
  }

  // Wide-band 15 rem right rail aligns with File Overview's legend rail and clears Recent Activity & KPress TOC.
  assert.ok(afterLight.pulseRail && afterLight.legendRail && afterLight.tocRail);
  assert.ok(
    afterLight.pulseRail.bottom <= afterLight.recentPanelTop + TOLERANCE_PX,
    `pulse rail bottom ${afterLight.pulseRail.bottom} overlapped Recent Activity top ${afterLight.recentPanelTop}`,
  );
  const expectedRailPx = 15 * afterLight.colors.remPx;
  assert.ok(
    Math.abs(afterLight.pulseRail.width - expectedRailPx) <= 1.0,
    `pulse rail width ${afterLight.pulseRail.width} != 15rem (${expectedRailPx})`,
  );
  assert.ok(
    Math.abs(afterLight.pulseRail.left - afterLight.legendRail.left) <= TOLERANCE_PX,
    `pulse rail left ${afterLight.pulseRail.left} != legend rail left ${afterLight.legendRail.left}`,
  );
  assert.ok(
    Math.abs(afterLight.pulseRail.width - afterLight.legendRail.width) <= TOLERANCE_PX,
    `pulse rail width ${afterLight.pulseRail.width} != legend rail width ${afterLight.legendRail.width}`,
  );
  assert.ok(
    afterLight.pulseRail.bottom <= afterLight.legendRail.top + TOLERANCE_PX,
    `pulse rail bottom ${afterLight.pulseRail.bottom} collided with File Overview legend rail top ${afterLight.legendRail.top}`,
  );
  assert.ok(
    afterLight.pulseRail.bottom <= afterLight.tocRail.top + TOLERANCE_PX,
    `pulse rail bottom ${afterLight.pulseRail.bottom} collided with README TOC top ${afterLight.tocRail.top}`,
  );
  assert.equal(
    afterLight.hasRailTopics,
    false,
    "Pulse right rail must not render repository topic tags above Releases",
  );
  assert.equal(afterLight.topicChips, 7, "expected 6 visible topics plus +4 more chip");
  assert.equal(afterLight.topicMoreText, "+4 more");
  assert.equal(
    afterLight.topicsBesideDescription,
    true,
    "repository topic tags must sit directly beside the description in the wide root view header",
  );
  assert.ok(
    afterLight.stackedCommitBars === 20 && afterLight.stackedAddSegs >= 20,
    `expected 20 stacked commit bars on bounded Overview repo, got bars=${afterLight.stackedCommitBars} addSegs=${afterLight.stackedAddSegs}`,
  );
  assert.ok(afterLight.compactCommitHeader, "expected compact stacked commit header on Overview");
  assert.equal(
    afterLight.compactCommitHeader.legendVisible,
    true,
    "expected compact stacked commit legend visible in wide Overview pane",
  );
  assert.ok(
    Math.abs(
      afterLight.compactCommitHeader.headerHeight - afterLight.compactCommitHeader.captionHeight,
    ) <= 0.1,
    `compact commit header height must lock to 1lh caption height (0px delta): ${JSON.stringify(afterLight.compactCommitHeader)}`,
  );
  assert.ok(
    Math.abs(afterLight.compactCommitHeader.captionTopDelta) <= 0.1,
    `compact commit caption must not shift vertically under legend swatch: ${JSON.stringify(afterLight.compactCommitHeader)}`,
  );
  assert.ok(
    Math.abs(
      afterLight.compactCommitHeader.captionTextBottom -
        afterLight.compactCommitHeader.legendTextBottom,
    ) <= 0.1,
    `compact commit caption and legend text must stay vertically aligned: ${JSON.stringify(afterLight.compactCommitHeader)}`,
  );
  assert.equal(afterLight.compactCommitHeader.swatchWidth, "8px");
  assert.equal(afterLight.compactCommitHeader.swatchHeight, "8px");
  assert.equal(afterLight.compactCommitHeader.swatchRadius, "0px");
  assert.ok(
    afterLight.cadenceCaption?.includes("commits · additions / deletions / merges") &&
      afterLight.cadenceCaption.includes("All time"),
    `expected explicit Overview stacked commit caption, got: ${afterLight.cadenceCaption}`,
  );
  assert.ok(
    afterLight.visibleAxisTicks.length >= 1,
    `expected visible Overview timeline axis ticks, got: ${JSON.stringify(afterLight.visibleAxisTicks)}`,
  );
  for (let i = 1; i < afterLight.visibleAxisTicks.length; i += 1) {
    assert.ok(
      afterLight.visibleAxisTicks[i].left >= afterLight.visibleAxisTicks[i - 1].right - 0.5,
      `Overview axis ticks overlapped: ${JSON.stringify(afterLight.visibleAxisTicks)}`,
    );
  }
  assert.equal(afterLight.contributorRows, 4, "expected 4 top contributors");
  const contributorsHeadingText = await d.evaluate(
    `document.querySelector(".repo-pulse-contributors .repo-pulse-col-heading")?.textContent?.replace(/\\s+/g, " ").trim() ?? ""`,
  );
  assert.ok(
    contributorsHeadingText.includes("Total"),
    `expected Top Contributors heading to include "Total", got: ${contributorsHeadingText}`,
  );

  // Invariant (E1): `[hidden]` on `.repo-pulse-rail` and `.repo-pulse-digest` must compute
  // `display: none` with zero phantom flex-gap height shift on README when hidden -> shown.
  const hiddenInvariant = await d.evaluate(`(() => {
    const view = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > [data-active-view="true"]');
    const rail = view?.querySelector(".repo-pulse-body > .repo-pulse-rail");
    const digest = view?.querySelector(".repo-pulse-body .repo-pulse-digest");
    const readme = view?.querySelector(".folder-overview-panel-document .kpress-prose");
    if (!rail || !digest || !readme) return null;
    const shownReadmeTop = readme.getBoundingClientRect().top;
    rail.hidden = true;
    const railHiddenDisplay = getComputedStyle(rail).display;
    const railHiddenHeight = rail.getBoundingClientRect().height;
    const hiddenReadmeTop = readme.getBoundingClientRect().top;
    rail.hidden = false;
    digest.hidden = true;
    const digestHiddenDisplay = getComputedStyle(digest).display;
    const digestHiddenHeight = digest.getBoundingClientRect().height;
    digest.hidden = false;
    return {
      railHiddenDisplay,
      railHiddenHeight,
      railShiftPx: Math.abs(hiddenReadmeTop - shownReadmeTop),
      digestHiddenDisplay,
      digestHiddenHeight,
    };
  })()`);
  assert.ok(hiddenInvariant, "failed to verify [hidden] layout invariant");
  assert.equal(hiddenInvariant.railHiddenDisplay, "none");
  assert.equal(hiddenInvariant.railHiddenHeight, 0);
  assert.ok(
    hiddenInvariant.railShiftPx <= TOLERANCE_PX,
    `hidden .repo-pulse-rail shifted README by ${hiddenInvariant.railShiftPx}px`,
  );
  assert.equal(hiddenInvariant.digestHiddenDisplay, "none");
  assert.equal(hiddenInvariant.digestHiddenHeight, 0);

  // ── 2. Independent collapsibility & persisted collapsed state across reloads ──
  await within("collapse_toggle", budgets.interact, async () => {
    // Collapse Pulse Overview only: Recent Activity and File Overview stay expanded.
    await d.evaluate(`(() => {
      const toggles = [...document.querySelectorAll(".folder-overview-panel:not([hidden]) .folder-overview-panel-toggle")];
      toggles[0].click();
    })()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const panels = [...document.querySelectorAll(".folder-overview-panel:not([hidden])")];
          const b0 = panels[0].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const b1 = panels[1].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const b2 = panels[2].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          return (
            panels[0].querySelector(".folder-overview-panel-toggle").getAttribute("aria-expanded") === "false" &&
            panels[1].querySelector(".folder-overview-panel-toggle").getAttribute("aria-expanded") === "true" &&
            b0 < 1 && b1 > 50 && b2 > 50
          );
        })()`,
        budgets.interact * 1000,
      ),
      "Pulse Overview did not collapse independently of Recent Activity and File Overview",
    );

    // Reload page: Pulse Overview stays collapsed while Recent Activity stays expanded!
    await navigate(`${githubBase}/view/`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const shown = ${COMMITTED_OVERVIEW};
          if (!shown) return false;
          const panels = [...shown.view.querySelectorAll(".folder-overview-panel:not([hidden])")];
          if (panels.length < 4) return false;
          const t0 = panels[0].querySelector(".folder-overview-panel-toggle")?.getAttribute("aria-expanded");
          const t1 = panels[1].querySelector(".folder-overview-panel-toggle")?.getAttribute("aria-expanded");
          const b0 = panels[0].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const b1 = panels[1].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          return t0 === "false" && t1 === "true" && b0 < 1 && b1 > 50;
        })()`,
        budgets.interact * 1000,
      ),
      "Pulse Overview collapsed state did not persist independently across reload",
    );

    // Re-expand Pulse Overview and collapse Recent Activity independently.
    await d.evaluate(`(() => {
      const toggles = [...document.querySelectorAll(".folder-overview-panel:not([hidden]) .folder-overview-panel-toggle")];
      toggles[0].click();
      toggles[1].click();
    })()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const panels = [...document.querySelectorAll(".folder-overview-panel:not([hidden])")];
          const b0 = panels[0].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const b1 = panels[1].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          return (
            panels[0].querySelector(".folder-overview-panel-toggle").getAttribute("aria-expanded") === "true" &&
            panels[1].querySelector(".folder-overview-panel-toggle").getAttribute("aria-expanded") === "false" &&
            b0 > 50 && b1 < 1
          );
        })()`,
        budgets.interact * 1000,
      ),
      "Recent Activity did not collapse independently",
    );

    // Reload page: Recent Activity stays collapsed while Pulse Overview stays expanded!
    await navigate(`${githubBase}/view/`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const shown = ${COMMITTED_OVERVIEW};
          if (!shown) return false;
          const panels = [...shown.view.querySelectorAll(".folder-overview-panel:not([hidden])")];
          if (panels.length < 4) return false;
          const t0 = panels[0].querySelector(".folder-overview-panel-toggle")?.getAttribute("aria-expanded");
          const t1 = panels[1].querySelector(".folder-overview-panel-toggle")?.getAttribute("aria-expanded");
          const b0 = panels[0].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const b1 = panels[1].querySelector(".folder-overview-panel-body").getBoundingClientRect().height;
          const desc = shown.pane.querySelector(":scope > .view-header .view-header-description");
          const hasDesc = Boolean(desc && !desc.hidden && desc.textContent?.trim());
          const homepage = shown.pane.querySelector(":scope > .view-header .view-header-homepage");
          const hasHomepage = Boolean(
            homepage &&
              !homepage.hidden &&
              homepage.querySelector(".view-header-homepage-link")?.getAttribute("href"),
          );
          return t0 === "true" && t1 === "false" && b0 > 50 && b1 < 1 && hasDesc && hasHomepage;
        })()`,
        budgets.interact * 1000,
      ),
      "Recent Activity collapsed state did not persist independently across reload",
    );

    // Re-expand Recent Activity to restore clean default expanded state.
    await d.evaluate(`(() => {
      const toggles = [...document.querySelectorAll(".folder-overview-panel:not([hidden]) .folder-overview-panel-toggle")];
      toggles[1].click();
    })()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const panels = [...document.querySelectorAll(".folder-overview-panel:not([hidden])")];
          return (
            panels[1].querySelector(".folder-overview-panel-toggle").getAttribute("aria-expanded") === "true" &&
            panels[1].querySelector(".folder-overview-panel-body").getBoundingClientRect().height > 50 &&
            Boolean(document.querySelector(".file-overview-body .file-type-summary-legend-item"))
          );
        })()`,
        budgets.interact * 1000,
      ),
      "Recent Activity did not re-expand cleanly",
    );
    report.persistedCollapse = { ok: true };
  });

  // ── 3. Standing persists across root tabs (Overview -> Treemap -> Overview) and refreshes on Treemap ──
  await within("treemap_tab", budgets.interact, async () => {
    await d.evaluate(
      `document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn[data-tab="treemap"]')?.click()`,
    );
    assert.ok(
      await d.waitFor(
        `(() => {
          const active = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active');
          const standing = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .view-header-standing');
          const desc = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .view-header-description');
          const homepage = document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .view-header .view-header-homepage');
          return (
            active?.dataset.tab === "treemap" &&
            standing?.textContent?.includes("12.4k") &&
            Boolean(desc && !desc.hidden && desc.textContent?.trim()) &&
            Boolean(homepage && !homepage.hidden && homepage.querySelector(".view-header-homepage-link"))
          );
        })()`,
        budgets.interact * 1000,
      ),
      "root standing did not stay visible on Treemap tab",
    );
    const postsBeforeTreemapRefresh = recordedUrls.filter((u) =>
      u.includes("/api/plugin/github/repo-metadata-refresh"),
    ).length;
    await d.evaluate(`document.getElementById("nav-refresh")?.click()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const btn = document.getElementById("nav-refresh");
          return Boolean(btn && !btn.dataset.refreshing && btn.getAttribute("aria-disabled") !== "true");
        })()`,
        budgets.interact * 1000,
      ),
      "shell Refresh on root Treemap did not settle cleanly",
    );
    const postsAfterTreemapRefresh = recordedUrls.filter((u) =>
      u.includes("/api/plugin/github/repo-metadata-refresh"),
    ).length;
    assert.ok(
      postsAfterTreemapRefresh > postsBeforeTreemapRefresh,
      `expected shell Refresh on root Treemap to refresh repo-metadata (${postsBeforeTreemapRefresh} -> ${postsAfterTreemapRefresh})`,
    );
    await d.evaluate(
      `document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn[data-tab="overview"]')?.click()`,
    );
    assert.ok(
      await d.waitFor(
        `document.querySelector('.preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar > .tab-btn.active')?.dataset.tab === "overview"`,
        budgets.interact * 1000,
      ),
      "did not switch back to Overview tab",
    );
  });

  // ── 4. Dark theme check & narrow-band stacking check ──
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "dark" }],
  });
  await d.evaluate(`(() => {
    document.documentElement.classList.remove("theme-anim");
    document.documentElement.setAttribute("data-theme", "dark");
  })()`);
  await d.frames(2);
  const afterDark = await d.evaluate(MEASURE_GITHUB_LAYOUT);
  assert.notEqual(
    afterDark.colors.bg,
    afterLight.colors.bg,
    "dark theme background must differ from light",
  );
  assert.notEqual(
    afterDark.colors.text,
    afterLight.colors.text,
    "dark theme text ink must differ from light",
  );
  assert.ok(
    Math.abs(afterDark.pulseRail.left - afterDark.legendRail.left) <= TOLERANCE_PX,
    "dark theme pulse rail drifted from legend rail",
  );
  assert.deepEqual(
    afterDark.railReleases?.rows.map((r) => r.tag),
    expectedRailReleaseTags,
    "dark theme rail releases drifted",
  );
  assert.ok(
    afterDark.contributorTracks.maxLeftDelta <= TOLERANCE_PX &&
      afterDark.contributorTracks.maxRightDelta <= TOLERANCE_PX,
    `dark theme contributor share bars drifted: ${JSON.stringify(afterDark.contributorTracks)}`,
  );
  assertBranchSubgridLayout(afterDark, "wide dark");

  // Switch back to light and check narrow-band (900px) stacking with 0 horizontal overflow.
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await d.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
  await resize(900, 900);
  await d.frames(2);
  const narrow = await d.evaluate(MEASURE_GITHUB_LAYOUT);
  assert.ok(narrow.paneOverflowPx <= 1, `narrow pane overflowed by ${narrow.paneOverflowPx}px`);
  assert.ok(
    narrow.pulseRail && narrow.pulseRail.top >= narrow.pulseMainBottom - 1.5,
    `narrow pulse rail did not stack below main (${narrow.pulseRail?.top} < ${narrow.pulseMainBottom})`,
  );
  assert.deepEqual(
    narrow.railReleases?.rows.map((r) => r.tag),
    expectedRailReleaseTags,
    "narrow viewport rail releases drifted",
  );
  for (const relRow of narrow.railReleases.rows) {
    assert.ok(relRow.ageText.length > 0, `narrow release ${relRow.tag} missing age`);
    assert.ok(
      relRow.right <= narrow.pulseRail.right + 1.0,
      `narrow release ${relRow.tag} overflowed rail (${relRow.right} > ${narrow.pulseRail.right})`,
    );
  }
  await assertHeadingActionRowsNeverCollide("narrow light");
  assert.ok(
    narrow.contributorTracks.maxLeftDelta <= TOLERANCE_PX &&
      narrow.contributorTracks.maxRightDelta <= TOLERANCE_PX,
    `narrow contributor share bars drifted: ${JSON.stringify(narrow.contributorTracks)}`,
  );
  assertBranchSubgridLayout(narrow, "narrow light");
  assert.ok(
    narrow.visibleAxisTicks.length >= 1,
    `expected visible narrow Overview timeline axis ticks, got: ${JSON.stringify(narrow.visibleAxisTicks)}`,
  );
  for (let i = 1; i < narrow.visibleAxisTicks.length; i += 1) {
    assert.ok(
      narrow.visibleAxisTicks[i].left >= narrow.visibleAxisTicks[i - 1].right - 0.5,
      `narrow Overview axis ticks overlapped: ${JSON.stringify(narrow.visibleAxisTicks)}`,
    );
  }
  await resize(1920, 900);
  await d.frames(2);

  // ── 5. Avatar <img> identity preservation across async refresh repaint ──
  await within("avatar_repaint", budgets.interact, async () => {
    augmentPulseWithAvatar = true;
    await d.evaluate(`(() => {
      const h = window.metabrowser.objects.projection({
        name: "git-pulse",
        params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
      });
      return h.refresh().finally(() => h.release());
    })()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const img = document.querySelector(".repo-pulse-contributors-list img");
          return Boolean(img && img.complete && img.naturalWidth > 0);
        })()`,
        budgets.interact * 1000,
      ),
      "contributor avatar image did not load",
    );
    const beforeCommitsText = await d.evaluate(`(() => {
      window.__pulseAvatarImgBefore = document.querySelector(".repo-pulse-contributors-list img");
      return document.querySelector(".repo-pulse-commits-btn")?.textContent?.trim() ?? "";
    })()`);
    await d.evaluate(`(() => {
      const h = window.metabrowser.objects.projection({
        name: "git-pulse",
        params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
      });
      return h.refresh().finally(() => h.release());
    })()`);
    await d.frames(2);
    const avatarCheck = await d.evaluate(`(() => {
      const img = document.querySelector(".repo-pulse-contributors-list img");
      return {
        preserved: Boolean(img && img === window.__pulseAvatarImgBefore),
        complete: Boolean(img && img.complete && img.naturalWidth > 0),
        afterCommitsText: document.querySelector(".repo-pulse-commits-btn")?.textContent?.trim() ?? "",
      };
    })()`);
    augmentPulseWithAvatar = false;
    assert.equal(avatarCheck.preserved, true, "avatar <img> node was recreated on repaint");
    assert.equal(avatarCheck.complete, true, "avatar <img> lost decoded state after repaint");
    assert.notEqual(
      avatarCheck.afterCommitsText,
      beforeCommitsText,
      "commit count did not update on pulse refresh",
    );
    report.avatarPreserved = avatarCheck;
  });

  // ── 5a: Verb-first Recent Activity rows in light, dark, and narrow panes ──
  await within("recent_activity_highlights", budgets.interact, async () => {
    const refreshMockUpdates = async () => {
      for (let attempt = 0; attempt < 3; attempt += 1) {
        const revBefore = mockUpdatesRevision;
        await d.evaluate(`(() => {
          const h = window.metabrowser.objects.projection({
            name: "updates",
            params: { window: "30d", scope: "default" },
          });
          return h.refresh().finally(() => h.release());
        })()`);
        if (mockUpdatesRevision > revBefore) {
          return;
        }
      }
    };
    mockUpdatesHighlights = true;
    mockUpdatesCommentCount = 4;
    await refreshMockUpdates();
    assert.ok(
      await d.waitFor(
        `(() => {
          const rows = [...document.querySelectorAll(".repo-recent-activity-list .repo-pulse-activity-row")];
          if (rows.length !== 4) return false;
          const badge0 = rows[0].querySelector(".pulse-digest-verb-badge")?.textContent?.trim();
          const img = rows[1].querySelector(".repo-pulse-activity-actor img");
          return badge0 === "Stack landed" && Boolean(img && img.complete && img.naturalWidth > 0);
        })()`,
        budgets.interact * 1000,
      ),
      "Recent Activity verb-first rows did not paint",
    );
    await d.frames(2);

    const measureRecentRows = `(() => {
      const pane = document.querySelector(".preview-pane");
      const rows = [...document.querySelectorAll(".repo-recent-activity-list .repo-pulse-activity-row")];
      return {
        theme: document.documentElement.getAttribute("data-theme") || "light",
        paneOverflowPx: pane ? pane.scrollWidth - pane.clientWidth : 0,
        bodyBg: getComputedStyle(document.body).backgroundColor,
        rows: rows.map((row) => {
          const rect = row.getBoundingClientRect();
          const icon = row.querySelector(".repo-pulse-activity-icon");
          const badge = row.querySelector(".pulse-digest-verb-badge");
          const entityRef = row.querySelector(".pulse-digest-entity-ref");
          const title = row.querySelector(".repo-pulse-activity-title");
          const actorWrap = row.querySelector(".repo-pulse-activity-actor");
          const actorIdentity = actorWrap?.querySelector(".actor-identity");
          const actorAvatar = actorIdentity?.querySelector(".actor-avatar");
          const comment = row.querySelector(".pulse-digest-comment-tally");
          const commentNum = row.querySelector(".pulse-digest-comment-tally-num");
          const iconRect = icon?.getBoundingClientRect();
          const badgeRect = badge?.getBoundingClientRect();
          const actorRect =
            actorWrap && !actorWrap.hidden ? actorWrap.getBoundingClientRect() : null;
          const commentRect = comment && !comment.hidden ? comment.getBoundingClientRect() : null;
          const rowMid = (rect.top + rect.bottom) / 2;
          return {
            badgeText: badge?.textContent?.trim() ?? "",
            badgeBg: badge ? getComputedStyle(badge).backgroundColor : null,
            badgeColor: badge ? getComputedStyle(badge).color : null,
            iconColor: icon ? getComputedStyle(icon).color : null,
            iconHasCheckmark: Boolean(
              icon?.querySelector('svg path[d="m15 6.5 2 2 4-4"]') &&
                icon?.querySelectorAll("svg circle").length === 2,
            ),
            entityRef: entityRef && !entityRef.hidden ? entityRef.textContent?.trim() : null,
            entityRefColor: entityRef && !entityRef.hidden ? getComputedStyle(entityRef).color : null,
            entityRefWeight:
              entityRef && !entityRef.hidden
                ? Number.parseInt(getComputedStyle(entityRef).fontWeight, 10)
                : null,
            entityRefAfterTitle: Boolean(
              entityRef &&
                !entityRef.hidden &&
                title &&
                entityRef.getBoundingClientRect().left >= title.getBoundingClientRect().right - 1,
            ),
            bodyColor: getComputedStyle(document.body).color,
            titleTruncated: Boolean(title && title.scrollWidth > title.clientWidth + 1),
            actorVisible: Boolean(actorWrap && !actorWrap.hidden),
            actorIconOnly: Boolean(actorIdentity?.classList.contains("actor-identity-icon-only")),
            actorHasNameEl: Boolean(actorWrap?.querySelector(".actor-name")),
            actorVisibleText: actorWrap?.textContent?.trim() ?? "",
            actorAriaLabel: actorIdentity?.getAttribute("aria-label") ?? null,
            actorTip: actorIdentity?.getAttribute("data-tip-text") ?? null,
            actorHasAvatarImg: Boolean(actorAvatar?.querySelector("img")),
            actorHasFallbackSvg: Boolean(actorAvatar?.querySelector("svg")),
            actorMidDelta: actorRect ? Math.abs((actorRect.top + actorRect.bottom) / 2 - rowMid) : 0,
            commentVisible: Boolean(comment && getComputedStyle(comment).display !== "none"),
            commentText: commentNum?.textContent?.trim() ?? "",
            commentHasSvg: Boolean(comment?.querySelector("svg")),
            height: Number(rect.height.toFixed(2)),
            overflowPx: Math.max(0, row.scrollWidth - row.clientWidth),
            iconMidDelta: iconRect ? Math.abs((iconRect.top + iconRect.bottom) / 2 - rowMid) : 0,
            badgeMidDelta: badgeRect ? Math.abs((badgeRect.top + badgeRect.bottom) / 2 - rowMid) : 0,
            commentMidDelta: commentRect
              ? Math.abs((commentRect.top + commentRect.bottom) / 2 - rowMid)
              : 0,
          };
        }),
      };
    })()`;

    const recentLight = await d.evaluate(measureRecentRows);
    assert.equal(recentLight.rows.length, 4);
    assert.deepEqual(
      recentLight.rows.map((r) => r.badgeText),
      ["Stack landed", "Merged", "Opened", "Released"],
    );
    assert.equal(recentLight.rows[0].entityRef, "Stack #12");
    assert.equal(recentLight.rows[1].entityRef, "#42");
    for (const r of recentLight.rows.filter((row) => row.entityRef !== null)) {
      assert.equal(
        r.entityRefColor,
        r.bodyColor,
        `Overview entity ref ${r.entityRef} must use normal text ink (mb-uvc1)`,
      );
      assert.ok(
        (r.entityRefWeight ?? 0) >= 600,
        `Overview entity ref ${r.entityRef} must be bold (got ${r.entityRefWeight})`,
      );
      assert.equal(
        r.entityRefAfterTitle,
        true,
        `Overview entity ref ${r.entityRef} must follow the title on the right`,
      );
    }
    assert.equal(recentLight.rows[1].iconHasCheckmark, true);
    assert.equal(recentLight.rows[1].commentVisible, true);
    assert.equal(recentLight.rows[1].commentText, "4");
    assert.equal(recentLight.rows[1].commentHasSvg, true);
    assert.equal(recentLight.rows[1].titleTruncated, true);
    assert.equal(recentLight.rows[2].commentVisible, false);
    for (const r of recentLight.rows.filter((row) => row.actorVisible)) {
      assert.equal(
        r.actorIconOnly,
        true,
        `Overview activity actor must be icon-only: ${JSON.stringify(r)}`,
      );
      assert.equal(
        r.actorHasNameEl,
        false,
        `Overview activity actor must omit .actor-name: ${JSON.stringify(r)}`,
      );
      assert.equal(
        r.actorVisibleText,
        "",
        `Overview activity actor must render no visible name text: ${JSON.stringify(r)}`,
      );
      assert.ok(
        r.actorAriaLabel,
        `Overview activity actor must keep accessible aria-label: ${JSON.stringify(r)}`,
      );
      assert.ok(
        r.actorTip,
        `Overview activity actor must keep hover data-tip-text: ${JSON.stringify(r)}`,
      );
      assert.ok(r.actorMidDelta <= 2.5, `actor centerline drifted (${r.actorMidDelta}px)`);
    }
    assert.equal(recentLight.rows[1].actorHasAvatarImg, true);
    assert.equal(recentLight.rows[1].actorAriaLabel, "Alice");
    assert.equal(recentLight.rows[1].actorTip, "Alice (@octo-alice)");
    assert.equal(recentLight.rows[2].actorHasAvatarImg, false);
    assert.equal(recentLight.rows[2].actorHasFallbackSvg, true);
    assert.equal(recentLight.rows[2].actorAriaLabel, "Bob");
    assert.equal(recentLight.rows[2].actorTip, "Bob");
    assert.ok(recentLight.paneOverflowPx <= 1);
    for (const row of recentLight.rows) {
      assert.ok(
        row.height <= 36,
        `Overview activity row wrapped (${row.height}px): ${JSON.stringify(row)}`,
      );
      assert.ok(
        row.overflowPx <= 1,
        `Overview activity row overflowed (${row.overflowPx}px): ${JSON.stringify(row)}`,
      );
      assert.ok(row.iconMidDelta <= 2.5, `icon centerline drifted (${row.iconMidDelta}px)`);
      assert.ok(row.badgeMidDelta <= 2.5, `badge centerline drifted (${row.badgeMidDelta}px)`);
      assert.ok(
        row.commentMidDelta <= 2.5,
        `comment tally centerline drifted (${row.commentMidDelta}px)`,
      );
      assert.notEqual(row.badgeBg, recentLight.bodyBg, "verb badge background must stand off --bg");
    }

    // Preserve Recent Activity actor avatar <img> DOM identity across a live /api/updates repaint.
    await d.evaluate(`(() => {
      const rows = document.querySelectorAll(".repo-recent-activity-list .repo-pulse-activity-row");
      window.__recentActivityAvatarBefore = rows[1]?.querySelector(".repo-pulse-activity-actor img") ?? null;
    })()`);
    mockUpdatesCommentCount = 5;
    await refreshMockUpdates();
    assert.ok(
      await d.waitFor(
        `document.querySelectorAll(".repo-recent-activity-list .repo-pulse-activity-row")[1]?.querySelector(".pulse-digest-comment-tally-num")?.textContent?.trim() === "5"`,
        budgets.interact * 1000,
      ),
      "Recent Activity merged pull request comment count did not repaint to 5",
    );
    const recentAvatarCheck = await d.evaluate(`(() => {
      const img = document.querySelectorAll(".repo-recent-activity-list .repo-pulse-activity-row")[1]?.querySelector(".repo-pulse-activity-actor img");
      return {
        preserved: Boolean(img && img === window.__recentActivityAvatarBefore),
        complete: Boolean(img && img.complete && img.naturalWidth > 0),
      };
    })()`);
    assert.equal(
      recentAvatarCheck.preserved,
      true,
      "Recent Activity avatar <img> recreated on repaint",
    );
    assert.equal(
      recentAvatarCheck.complete,
      true,
      "Recent Activity avatar <img> lost decoded state",
    );

    // Dark theme verification for verb badges and semantic icon tones.
    await cdp.send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value: "dark" }],
    });
    await d.evaluate(`document.documentElement.setAttribute("data-theme", "dark")`);
    await d.frames(2);
    const recentDark = await d.evaluate(measureRecentRows);
    assert.equal(recentDark.rows.length, 4);
    assert.notEqual(recentDark.rows[1].badgeBg, recentLight.rows[1].badgeBg);
    assert.notEqual(recentDark.rows[1].badgeColor, recentLight.rows[1].badgeColor);
    assert.notEqual(recentDark.rows[1].badgeBg, recentDark.bodyBg);

    // Narrow pane (900px) single-line & zero-overflow check.
    await cdp.send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value: "light" }],
    });
    await d.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);
    await resize(900, 900);
    await d.frames(2);
    const recentNarrow = await d.evaluate(measureRecentRows);
    assert.ok(recentNarrow.paneOverflowPx <= 1);
    for (const row of recentNarrow.rows) {
      assert.ok(row.height <= 36, `narrow Overview activity row wrapped (${row.height}px)`);
      assert.ok(
        row.overflowPx <= 1,
        `narrow Overview activity row overflowed (${row.overflowPx}px)`,
      );
    }

    await resize(1920, 900);
    await d.frames(2);
    mockUpdatesHighlights = false;
    report.recentActivityHighlights = {
      badges: recentLight.rows.map((r) => r.badgeText),
      mergedCheckmark: recentLight.rows[1].iconHasCheckmark,
      commentShownFor42: recentLight.rows[1].commentVisible,
      commentHiddenFor43: !recentLight.rows[2].commentVisible,
      avatarPreserved: recentAvatarCheck.preserved,
      lightDarkBadgeBgDistinct: recentDark.rows[1].badgeBg !== recentLight.rows[1].badgeBg,
      narrowMaxOverflowPx: Math.max(...recentNarrow.rows.map((r) => r.overflowPx)),
    };
  });

  // ── 5b. Clicking a release row in Overview's right rail opens Pulse (L) at #pulse-releases ──
  await within("rail_release_nav", budgets.interact, async () => {
    await d.evaluate(`document.querySelector(".repo-pulse-rail-release-link")?.click()`);
    assert.ok(
      await d.waitFor(
        `(() => {
          const pane = document.querySelector(".preview-pane");
          const activeHost = pane?.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') ?? pane;
          const active = activeHost?.querySelector(":scope > .tab-bar > .tab-btn.active");
          const view = activeHost?.querySelector(':scope > [data-active-view="true"]');
          if (!active || active.dataset.tab !== "pulse" || !view) return false;
          const toggle = view.querySelector(".folder-pulse-releases .folder-pulse-section-toggle");
          const body = view.querySelector(".folder-pulse-releases .folder-pulse-section-body");
          const tags = [...view.querySelectorAll(".folder-pulse-releases .git-ref-label")].map((el) =>
            el.textContent?.trim(),
          );
          return (
            toggle?.getAttribute("aria-expanded") === "true" &&
            body?.hidden === false &&
            tags.includes("v1.2.0")
          );
        })()`,
        budgets.interact * 1000,
      ),
      "clicking a rail release row did not open Pulse (L) with Releases expanded",
    );
    report.railReleases = {
      tags: afterLight.railReleases.rows.map((r) => r.tag),
      ages: afterLight.railReleases.rows.map((r) => r.ageText),
      headingText: afterLight.railReleases.headingText,
      clickNavigatedToPulseReleases: true,
    };
  });

  report.contributorShareAlignment = {
    wide: {
      maxLeftDelta: Number(afterLight.contributorTracks.maxLeftDelta.toFixed(2)),
      maxRightDelta: Number(afterLight.contributorTracks.maxRightDelta.toFixed(2)),
      commitTexts: afterLight.contributorTracks.rows.map((r) => r.commitsText),
      ageTexts: afterLight.contributorTracks.rows.map((r) => r.ageText),
    },
    dark: {
      maxLeftDelta: Number(afterDark.contributorTracks.maxLeftDelta.toFixed(2)),
      maxRightDelta: Number(afterDark.contributorTracks.maxRightDelta.toFixed(2)),
    },
    narrow: {
      maxLeftDelta: Number(narrow.contributorTracks.maxLeftDelta.toFixed(2)),
      maxRightDelta: Number(narrow.contributorTracks.maxRightDelta.toFixed(2)),
    },
  };

  // ── 6. Local-only Git repo degrades cleanly offline (0 GitHub metadata requests) ──
  // Unload `githubBase` before clearing `recordedUrls` and scope network checks to the
  // target server origin so late SSE/refresh work from the previous origin cannot bleed in.
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload GitHub page to about:blank",
  );
  recordedUrls.length = 0;
  await within("local_git_nav", budgets.nav, () => navigate(`${localGitBase}/view/`));
  await reach(
    "local_git_ready",
    `(() => {
      const shown = ${COMMITTED_OVERVIEW};
      if (!shown) return false;
      const hasContributors = shown.view.querySelectorAll(".repo-pulse-contributor-row").length >= 2;
      const hasLegend = Boolean(shown.view.querySelector(".file-overview-body .file-type-summary-legend-item"));
      return hasContributors && hasLegend;
    })()`,
  );
  const localCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_OVERVIEW};
    return {
      hasStanding: Boolean(shown.pane.querySelector(".view-header-standing")),
      hasNotice: Boolean(shown.view.querySelector(".repo-pulse-notice")),
      panels: [...shown.view.querySelectorAll(".folder-overview-panel:not([hidden]) .folder-overview-panel-toggle")]
        .map((el) => el.textContent.trim()),
      commitsText: shown.view.querySelector(".repo-pulse-commits-btn")?.textContent?.trim() ?? "",
      sparklineBars: shown.view.querySelectorAll(".repo-pulse-spark-bar").length,
      stackedCommitBars: shown.view.querySelectorAll(".pulse-commit-bar-slot").length,
    };
  })()`);
  const localGithubReqs = recordedUrls.filter(
    (u) => u.startsWith(localGitBase) && u.includes("/api/plugin/github/repo-metadata"),
  );
  assert.equal(localCheck.hasStanding, false, "local-only Git repo should not emit standing row");
  assert.equal(
    localCheck.hasNotice,
    false,
    "local-only Git repo should show no GitHub error notice",
  );
  assert.deepEqual(localCheck.panels, [
    "Repo Summary",
    "Recent Activity",
    "Files Summary",
    "README",
  ]);
  assert.equal(
    localGithubReqs.length,
    0,
    `local-only Git repo (${localGitBase}) made GitHub metadata requests: ${localGithubReqs}`,
  );

  // ── 7. Plain folder hides repo.pulse with 0 pulse & 0 metadata requests ──
  await navigate("about:blank");
  assert.ok(
    await d.waitFor(`location.href === "about:blank"`, budgets.nav * 1000),
    "did not unload local Git page to about:blank",
  );
  recordedUrls.length = 0;
  await within("plain_folder_nav", budgets.nav, () => navigate(`${plainFolderBase}/view/`));
  await reach(
    "plain_folder_ready",
    `(() => {
      const shown = ${COMMITTED_OVERVIEW};
      if (!shown) return false;
      const hasReadme = Boolean(shown.view.querySelector(".folder-overview-panel-document .kpress-prose p"));
      const hasRollup = Boolean(shown.view.querySelector(".file-type-summary-details-toggle"));
      return hasReadme && hasRollup;
    })()`,
  );
  const plainCheck = await d.evaluate(`(() => {
    const shown = ${COMMITTED_OVERVIEW};
    return {
      hasStanding: Boolean(shown.pane.querySelector(".view-header-standing")),
      panels: [...shown.view.querySelectorAll(".folder-overview-panel:not([hidden]) .folder-overview-panel-toggle")]
        .map((el) => el.textContent.trim()),
    };
  })()`);
  const plainPulseReqs = recordedUrls.filter(
    (u) =>
      u.startsWith(plainFolderBase) &&
      (u.includes("/api/git/pulse") ||
        u.includes("/api/updates") ||
        u.includes("/api/plugin/github/repo-metadata") ||
        u.includes("pulse-tab.css") ||
        u.includes("activity.css") ||
        u.includes("contributors.css")),
  );
  assert.equal(plainCheck.hasStanding, false, "plain folder should not emit standing row");
  assert.deepEqual(plainCheck.panels, ["Files Summary", "README"]);
  assert.equal(
    plainPulseReqs.length,
    0,
    `plain folder (${plainFolderBase}) made unexpected pulse/metadata requests: ${plainPulseReqs}`,
  );

  report.githubShift = {
    standingHeightDelta: Math.abs(afterLight.standingHeight - beforeStanding.standingHeight),
    tabBarTopUnexpectedDelta: Math.abs(
      afterLight.tabBarTop - beforeStanding.tabBarTop - expectedHomepageDelta,
    ),
    readmeOffsetDelta: Math.abs(
      afterLight.readmeTop -
        afterLight.tabBarTop -
        (beforeStanding.readmeTop - beforeStanding.tabBarTop),
    ),
    homepageHeight: afterLight.headerHomepageHeight,
    homepageHasIcon: afterLight.homepageHasIcon,
    hasRailHomepage: afterLight.hasRailHomepage,
  };
  report.themes = { light: afterLight.colors, dark: afterDark.colors };
  report.localCheck = localCheck;
  report.plainCheck = plainCheck;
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
