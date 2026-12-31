// Lazy-loaded `Contributors` (`C`) folder view and in-app Contributor Profile panel.
//
// Consumes the shared `mb.objects` projections (`"git-contributors"`, `"git-contributor"`,
// and on GitHub roots `"github-contributors"`), loads `contributors.css` on demand, routes
// `.view-header-end[data-counterpart]` to `view: "contributors"` while active, preserves
// avatar `<img>` DOM nodes across repaints, and wires into the shell's single navigation
// Refresh (`refresh() => Promise<true>`).

import {
  CONTRIBUTOR_WINDOWS,
  CONTRIBUTORS_PAGE_LIMIT,
  capDetailGitIds,
  collectEnrichmentTargets,
  createIdentityAsk,
  describeContributorProfile,
  describeContributorsView,
  formatContributorFragment,
  hasGitHubQueryMatch,
  parseContributorFragment,
  resolveSelectedContributor,
} from "./contributors-model.js";
import {
  createFolderHealthReporter,
  createGitHubNoticePainter,
  describeFolderGitHubState,
  pickWorstFolderHealth,
} from "./github-notice.js";
import { exactTimestampTip, headingTallyHtml, renderDigestLinkRow } from "./pulse-digest-rows.js";
import {
  buildGuideDensityMap,
  describeBucketUnitPlural,
  paintTimelineAxis,
  paintTimelineBars,
} from "./pulse-timeline-chart.js";

const FIRST_PAINT_WAIT_MS = 100;
// Bounds stylesheet wait in environments where `<link>` implements `sheet` without firing `load`.
const STYLESHEET_WAIT_CAP_MS = 250;
const SEARCH_DEBOUNCE_MS = 180;
let contributorsInstanceSequence = 0;

/** @type {WeakMap<Document, {promise: Promise<void>, link: Element | null}>} */
const loadedSheets = new WeakMap();
/** @type {WeakSet<Document>} */
const settledSheets = new WeakSet();

/**
 * Activate a non-blocking `<link rel="stylesheet" media="print">` once loaded or when
 * an interactive tab render needs the stylesheet immediately.
 * @param {Element} el
 */
function activateStylesheetMedia(el) {
  if ("media" in el && /** @type {HTMLLinkElement} */ (el).media === "print") {
    /** @type {HTMLLinkElement} */ (el).media = "all";
  }
}

/**
 * Load `contributors.css` once per document without adding any bytes to startup or to folders
 * that never open the Contributors tab. Resolves immediately in browserless fake documents
 * whose `<link>` elements do not implement stylesheet loading (`!("sheet" in link)`). When
 * `options.nonBlocking` is true (T2 idle preload), attaches with `media="print"` and flips
 * to `"all"` on load so Overview paint is never blocked. An interactive call
 * (`nonBlocking !== true`) eagerly promotes any in-flight `media="print"` link to `"all"`.
 *
 * @param {Document} doc
 * @param {{nonBlocking?: boolean}} [options]
 * @returns {Promise<void>}
 */
export function ensureContributorsStyles(doc, options = {}) {
  const nonBlocking = options.nonBlocking === true;
  const cached = loadedSheets.get(doc);
  if (cached) {
    if (!nonBlocking && cached.link) {
      activateStylesheetMedia(cached.link);
    }
    return cached.promise;
  }
  const href = new URL("./contributors.css", import.meta.url).href;
  const existing =
    typeof doc.querySelector === "function"
      ? doc.querySelector(`link[rel="stylesheet"][href="${href}"]`)
      : null;
  let failedSync = false;
  /** @type {Element | null} */
  let linkEl = null;
  /** @type {Promise<void>} */
  let pending;
  if (existing) {
    linkEl = existing;
    if (!nonBlocking) {
      activateStylesheetMedia(existing);
    }
    if (!("sheet" in existing) || /** @type {HTMLLinkElement} */ (existing).sheet) {
      activateStylesheetMedia(existing);
      settledSheets.add(doc);
      pending = Promise.resolve();
    } else {
      pending = new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) {
            return;
          }
          done = true;
          clearTimeout(cap);
          activateStylesheetMedia(existing);
          settledSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedSheets.get(doc)?.promise === pending) {
            loadedSheets.delete(doc);
          }
          if (typeof existing.remove === "function") {
            existing.remove();
          } else {
            existing.parentNode?.removeChild(existing);
          }
          resolve();
        };
        const cap = setTimeout(finish, STYLESHEET_WAIT_CAP_MS);
        existing.addEventListener("load", finish, { once: true });
        existing.addEventListener("error", onError, { once: true });
      });
    }
  } else if (!doc.head || typeof doc.createElement !== "function") {
    settledSheets.add(doc);
    pending = Promise.resolve();
  } else {
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    linkEl = link;
    if (!("sheet" in link)) {
      doc.head.append(link);
      settledSheets.add(doc);
      pending = Promise.resolve();
    } else {
      if (nonBlocking) {
        link.media = "print";
      }
      pending = new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) {
            return;
          }
          done = true;
          clearTimeout(cap);
          activateStylesheetMedia(link);
          settledSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedSheets.get(doc)?.promise === pending) {
            loadedSheets.delete(doc);
          }
          if (typeof link.remove === "function") {
            link.remove();
          } else {
            link.parentNode?.removeChild(link);
          }
          resolve();
        };
        const cap = setTimeout(finish, STYLESHEET_WAIT_CAP_MS);
        link.addEventListener("load", finish, { once: true });
        link.addEventListener("error", onError, { once: true });
        doc.head.append(link);
      });
    }
  }
  if (!failedSync) {
    loadedSheets.set(doc, { promise: pending, link: linkEl });
  }
  return pending;
}

/**
 * Whether the served root is a GitHub repository root (never a subfolder or local-only Git repo).
 *
 * @param {Window["METABROWSER_REPOSITORY_CONTEXT"] | null | undefined} repoCtx
 * @returns {boolean}
 */
function isGithubRepoRoot(repoCtx) {
  return Boolean(
    repoCtx &&
      typeof repoCtx === "object" &&
      (typeof repoCtx.served_prefix !== "string" || repoCtx.served_prefix === "") &&
      typeof repoCtx.owner === "string" &&
      repoCtx.owner.length > 0 &&
      typeof repoCtx.name === "string" &&
      repoCtx.name.length > 0,
  );
}

/** @param {MouseEvent} event @returns {boolean} */
function isPlainPrimaryClick(event) {
  return (
    !event.defaultPrevented &&
    event.button === 0 &&
    !event.metaKey &&
    !event.ctrlKey &&
    !event.shiftKey &&
    !event.altKey
  );
}

/**
 * Render and mount the `Contributors` (`C`) folder view into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   isGithub?: boolean,
 *   pagePath?: string,
 *   debounceMs?: number,
 * }} [options]
 * @returns {Promise<Readonly<{ready: Promise<void>, refresh: () => Promise<boolean>, suspend: () => void, resume: () => void, dispose: () => void}>>}
 */
export async function renderContributorsView(container, _ctx, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  const stylesReady = ensureContributorsStyles(doc);
  const isGithub =
    options.isGithub !== undefined
      ? options.isGithub === true
      : isGithubRepoRoot(
          typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : null,
        );
  const debounceMs = options.debounceMs ?? SEARCH_DEBOUNCE_MS;

  /** @returns {string} */
  const currentPathname = () => {
    if (typeof options.pagePath === "string" && options.pagePath) {
      return options.pagePath;
    }
    if (typeof location !== "undefined" && typeof location.pathname === "string") {
      return location.pathname;
    }
    return "/view/";
  };
  const mountedPagePath = currentPathname();

  /** @returns {Element | null} */
  const findCounterpartSlot = () => {
    const sibling =
      container.parentElement && typeof container.parentElement.querySelector === "function"
        ? container.parentElement.querySelector(".view-header-end[data-counterpart]")
        : null;
    if (sibling) {
      return sibling;
    }
    return typeof doc.querySelector === "function"
      ? doc.querySelector(".view-header-end[data-counterpart]")
      : null;
  };

  /** @returns {string | null} */
  const readCurrentFragmentContributor = () => {
    const navFrag = mb.navigation?.current?.()?.fragment;
    const parsedNav = parseContributorFragment(navFrag);
    if (parsedNav) {
      return parsedNav;
    }
    const hashFrag = typeof location !== "undefined" ? location.hash : "";
    return parseContributorFragment(hashFrag);
  };

  // ── View state ────────────────────────────────────────────────────────
  /** @type {import("./contributors-model.js").ContributorWindow} */
  let activeWindow = "all";
  /** @type {import("./contributors-model.js").ContributorScope} */
  let activeScope = "default";
  /** @type {import("./contributors-model.js").ContributorSort} */
  let activeSort = "commits";
  let searchQuery = "";
  let includeBots = true;
  let includeCoauthors = false;
  /** @type {string | null} */
  let selectedId = readCurrentFragmentContributor();
  /** @type {string | null} */
  let renderedSelectedId = null;
  let identitiesExpanded = false;
  let disposed = false;
  let claimedCounterpart = false;
  let pinChangedEventSeen =
    typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  /** @type {ReturnType<typeof setTimeout> | null} */
  let searchDebounceTimer = null;
  // Whether this tab is the one in view, which decides how its rows are asked about: a
  // tab kept behind another asks from the share for work nobody is looking at. The
  // active-view subscription below says so at once; a host without one shows the tab.
  let inView = true;

  // ── Root DOM structure ────────────────────────────────────────────────
  const instanceId = `folder-contributors-${++contributorsInstanceSequence}`;
  const sortMenuId = `${instanceId}-sort-menu`;
  let sortMenuOpen = false;
  let lastSortMenuSig = "";

  const root = doc.createElement("div");
  root.className = "folder-contributors";

  // Toolbar using the shared `mb.filterControls` choice/check primitives.
  const filterControls = mb.filterControls;
  const toolbar = doc.createElement("div");
  toolbar.className = "folder-contributors-toolbar";

  const controlsStart = doc.createElement("div");
  controlsStart.className = "folder-contributors-toolbar-group folder-contributors-choice-groups";
  let lastChoicesSig = "";

  /** @param {string | null} defaultBranch */
  function paintChoiceGroups(defaultBranch) {
    const scopeLabel = defaultBranch ? `Default branch (${defaultBranch})` : "Default branch";
    const sig = JSON.stringify([activeWindow, activeScope, scopeLabel]);
    if (sig === lastChoicesSig) {
      return;
    }
    lastChoicesSig = sig;
    if (filterControls) {
      controlsStart.innerHTML =
        filterControls.groupHtml({
          key: "contributors-window",
          select: "one",
          layout: "joined",
          label: "Time window",
          options: CONTRIBUTOR_WINDOWS.map((w) => ({ value: w.id, label: w.label })),
          value: activeWindow,
        }) +
        filterControls.groupHtml({
          key: "contributors-scope",
          select: "one",
          layout: "joined",
          label: "Branch scope",
          options: [
            { value: "default", label: scopeLabel },
            { value: "all", label: "All branches" },
          ],
          value: activeScope,
        });
    }
  }
  paintChoiceGroups(null);

  const sortWrap = doc.createElement("span");
  sortWrap.className = "folder-contributors-sort";

  function paintSortMenu() {
    const sig = JSON.stringify([activeSort, sortMenuOpen, isGithub]);
    if (sig === lastSortMenuSig) {
      return;
    }
    lastSortMenuSig = sig;
    if (!filterControls) {
      return;
    }
    const restoreFocus =
      typeof filterControls.keepFocus === "function" ? filterControls.keepFocus(toolbar) : () => {};
    sortWrap.innerHTML = filterControls.menuGroupHtml({
      key: "contributors-sort",
      select: "one",
      label: "Sort contributors",
      anyLabel: "Commits",
      anyValue: "commits",
      options: [
        { value: "recent", label: "Recent activity" },
        ...(isGithub ? [{ value: "pulls", label: "Pull requests" }] : []),
        { value: "name", label: "Name" },
      ],
      value: activeSort,
      open: sortMenuOpen,
      menuId: sortMenuId,
    });
    restoreFocus();
  }
  paintSortMenu();

  const searchInput = doc.createElement("input");
  searchInput.type = "search";
  searchInput.className = "field folder-contributors-search";
  searchInput.placeholder = "Filter contributors";
  searchInput.setAttribute("aria-label", "Filter contributors");
  searchInput.addEventListener("input", () => {
    if (searchDebounceTimer !== null) {
      clearTimeout(searchDebounceTimer);
      searchDebounceTimer = null;
    }
    const apply = () => {
      searchDebounceTimer = null;
      if (disposed) {
        return;
      }
      const nextQ = searchInput.value;
      if (nextQ === searchQuery) {
        return;
      }
      searchQuery = nextQ;
      acquireDirectoryBase();
      repaint();
    };
    if (debounceMs <= 0) {
      apply();
    } else {
      searchDebounceTimer = setTimeout(apply, debounceMs);
    }
  });

  const checksWrap = doc.createElement("div");
  checksWrap.className = "folder-contributors-toolbar-group folder-contributors-checks";
  let lastChecksSig = "";

  function paintChecks() {
    const sig = JSON.stringify([includeBots, includeCoauthors]);
    if (sig === lastChecksSig) {
      return;
    }
    lastChecksSig = sig;
    if (filterControls) {
      checksWrap.innerHTML =
        filterControls.checkHtml({
          key: "contributors-bots",
          label: "Include bots",
          checked: includeBots,
        }) +
        filterControls.checkHtml({
          key: "contributors-coauthors",
          label: "Include co-authors",
          checked: includeCoauthors,
        });
    }
  }
  paintChecks();

  const freshnessEl = doc.createElement("span");
  freshnessEl.className = "folder-contributors-freshness";
  freshnessEl.hidden = true;

  const controlsEnd = doc.createElement("div");
  controlsEnd.className = "folder-contributors-toolbar-end";
  controlsEnd.append(sortWrap, searchInput, checksWrap, freshnessEl);

  toolbar.append(controlsStart, controlsEnd);

  const unbindToolbarControls = filterControls
    ? filterControls.bind(toolbar, {
        onChange(key, value, select) {
          if (select !== "one") {
            return;
          }
          if (
            key === "contributors-window" &&
            (value === "all" || value === "1y" || value === "90d" || value === "30d")
          ) {
            if (activeWindow === value) {
              return;
            }
            activeWindow = value;
            acquireDirectoryBase();
            repaint();
          } else if (key === "contributors-scope" && (value === "default" || value === "all")) {
            if (activeScope === value) {
              return;
            }
            activeScope = value;
            acquireDirectoryBase();
            repaint();
          }
        },
        onMenuToggle(key, open) {
          if (key === "contributors-sort") {
            sortMenuOpen = open;
            paintSortMenu();
          }
        },
        onMenuPick(key, value) {
          if (key !== "contributors-sort") {
            return;
          }
          const next = value === null ? "commits" : value;
          sortMenuOpen = false;
          if (
            next === "commits" ||
            next === "recent" ||
            next === "name" ||
            (next === "pulls" && isGithub)
          ) {
            if (activeSort !== next) {
              activeSort = next;
              acquireDirectoryBase();
            }
          }
          paintSortMenu();
          repaint();
        },
        onToggle(key, checked) {
          if (key === "contributors-bots") {
            includeBots = checked;
            paintChecks();
            acquireDirectoryBase();
            repaint();
          } else if (key === "contributors-coauthors") {
            includeCoauthors = checked;
            paintChecks();
            acquireDirectoryBase();
            repaint();
          }
        },
      })
    : () => {};

  // Notice slot (only shown on explicit error/rate-limit absence).
  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "folder-contributors-notice-slot";
  noticeSlot.hidden = true;

  // Loading / error / empty slot for whole view.
  const stateSlot = doc.createElement("div");
  stateSlot.className = "folder-contributors-state-slot";
  stateSlot.hidden = true;

  // Split layout: left/main (Band 1 Timeline + Band 2 Directory), right (Profile panel).
  const layoutEl = doc.createElement("div");
  layoutEl.className = "folder-contributors-layout";
  layoutEl.hidden = true;

  const mainCol = doc.createElement("div");
  mainCol.className = "folder-contributors-main";

  // Band 1: Aggregate timeline + summary strip.
  const timelineBand = doc.createElement("section");
  timelineBand.className = "folder-contributors-timeline-band";
  timelineBand.setAttribute("aria-label", "Commit activity timeline");

  const summaryStrip = doc.createElement("div");
  summaryStrip.className = "folder-contributors-summary-strip";
  const summaryHeading = doc.createElement("h2");
  summaryHeading.className = "section-heading folder-contributors-heading";
  // The tab's status slot, at the far end of the heading's line, where a mark's arrival
  // moves nothing: one mark while GitHub is being asked whose accounts the rows are.
  const summaryHead = doc.createElement("div");
  summaryHead.className = "folder-contributors-summary-head";
  const identityStatus = doc.createElement("span");
  identityStatus.className = "folder-contributors-identity-status";
  const identityMark = mb.createLoadingProgress("updating", "Loading GitHub accounts", doc);
  let identityMarkShown = false;
  summaryHead.append(summaryHeading, identityStatus);
  const summaryStats = doc.createElement("span");
  summaryStats.className = "folder-contributors-summary-stats";
  summaryStrip.append(summaryHead, summaryStats);

  const timelineBody = doc.createElement("div");
  timelineBody.className = "folder-contributors-timeline-body";
  const timelineCaptionEl = doc.createElement("div");
  timelineCaptionEl.className = "pulse-timeline-caption folder-contributors-timeline-caption";
  const timelineChart = doc.createElement("div");
  timelineChart.className = "folder-contributors-timeline-chart";
  timelineChart.setAttribute("role", "img");
  const axisLabels = doc.createElement("div");
  axisLabels.className = "pulse-timeline-axis folder-contributors-axis-labels";
  axisLabels.setAttribute("aria-hidden", "true");
  timelineBody.append(timelineCaptionEl, timelineChart, axisLabels);

  timelineBand.append(summaryStrip, timelineBody);

  // Band 2: Ranked contributor directory.
  const directorySection = doc.createElement("section");
  directorySection.className = "folder-contributors-directory";
  directorySection.setAttribute("aria-label", "Contributor directory");

  const listEl = doc.createElement("ul");
  listEl.className = "folder-contributors-list";

  const paginationRow = doc.createElement("div");
  paginationRow.className = "folder-contributors-pagination";
  paginationRow.hidden = true;
  const paginationText = doc.createElement("span");
  paginationText.className = "folder-contributors-pagination-count";
  const paginationSentinelHost = doc.createElement("div");
  paginationSentinelHost.className = "folder-contributors-pagination-sentinel";
  paginationRow.append(paginationText, paginationSentinelHost);

  directorySection.append(listEl, paginationRow);
  mainCol.append(timelineBand, directorySection);

  // Profile detail panel.
  const profileAside = doc.createElement("aside");
  profileAside.className = "folder-contributors-profile";
  profileAside.setAttribute("aria-label", "Contributor profile");
  profileAside.hidden = true;

  // Persistent profile header avatar slot so repaints keep the 48px `<img>` node alive!
  const profileHead = doc.createElement("div");
  profileHead.className = "folder-contributors-profile-head";
  const profileIdentityRow = doc.createElement("div");
  profileIdentityRow.className = "folder-contributors-profile-identity-row";
  const profileAvatarMount = doc.createElement("div");
  profileAvatarMount.className = "folder-contributors-profile-avatar-mount";
  const profileSubEl = doc.createElement("div");
  profileSubEl.className = "folder-contributors-profile-sub";
  const profileTitleWrap = doc.createElement("div");
  profileTitleWrap.className = "folder-contributors-profile-title-wrap";
  profileTitleWrap.append(profileAvatarMount, profileSubEl);
  profileIdentityRow.append(profileTitleWrap);
  const profileGithubLinkSlot = doc.createElement("div");
  profileGithubLinkSlot.className = "folder-contributors-github-link-slot";
  profileHead.append(profileIdentityRow, profileGithubLinkSlot);

  const profileBody = doc.createElement("div");
  profileBody.className = "folder-contributors-profile-body";

  profileAside.append(profileHead, profileBody);

  layoutEl.append(mainCol, profileAside);
  root.append(toolbar, noticeSlot, stateSlot, layoutEl);

  // ── Shared projection handles ─────────────────────────────────────────
  /** @type {MetabrowserProjectionHandle | null} */
  let baseDirHandle = null;
  /** @type {() => void} */
  let unsubBaseDir = () => {};
  let baseDirClientFilter = false;
  let baseDirKey = "";

  let loadingMore = false;
  let canLoadMore = false;
  /** @type {string | null} */
  let loadMoreError = null;
  const paginationSentinel = mb.mountInfiniteScrollSentinel(paginationSentinelHost, {
    label: "Loading more contributors",
    canLoadMore: () => canLoadMore,
    isLoading: () => loadingMore,
    hasError: () => loadMoreError !== null,
    errorMessage: () => loadMoreError ?? "Could not read the next page.",
    onLoadMore: () => loadNextPage(),
    onRetry: () => loadNextPage(),
    doc,
  });

  /** @type {MetabrowserProjectionHandle | null} */
  const ghHandle = isGithub ? mb.objects.projection({ name: "github-contributors" }) : null;
  const unsubGh = ghHandle ? ghHandle.subscribe(() => repaint()) : () => {};
  const identityAsk = ghHandle
    ? createIdentityAsk(ghHandle, mb, { revisit: () => repaint() })
    : null;
  /**
   * Forget which rows GitHub was asked about, so the next paint asks for every one again.
   * Only what the server's answers cannot show calls for it: the tab coming into view,
   * and saved data being reset. A reader's Refresh that was answered forgets too, where
   * it could not name every row (`refreshForReader`).
   */
  const forgetEnrichment = () => identityAsk?.forget();
  // A reset of saved GitHub data drops every profile it was told, so the rows are asked
  // about again once the restarted projection answers.
  const unsubSavedData = isGithub ? mb.savedGitHubData.subscribe(forgetEnrichment) : () => {};

  /** @type {MetabrowserProjectionHandle | null} */
  let detailHandle = null;
  /** @type {() => void} */
  let unsubDetail = () => {};
  let detailKey = "";

  /** @type {MetabrowserProjectionHandle | null} */
  let targetedGhHandle = null;
  /** @type {() => void} */
  let unsubTargetedGh = () => {};
  let targetedGhLogin = "";

  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  // ── Preserved DOM caches (avatar `<img>` survival across repaints) ────
  /**
   * @type {Map<string, {
   *   li: HTMLLIElement,
   *   anchor: HTMLAnchorElement,
   *   avatarUrl: string | null,
   *   actorWrap: HTMLSpanElement,
   *   rankEl: HTMLSpanElement,
   *   loginWrap: HTMLSpanElement,
   *   metaEl: HTMLSpanElement,
   *   sparklineEl: HTMLDivElement,
   *   sparkSig: string,
   *   metaSig: string,
   * }>}
   */
  const rowDomCache = new Map();

  /** @type {{avatarUrl: string | null, identityEl: HTMLElement | null}} */
  const profileAvatarCache = { avatarUrl: null, identityEl: null };

  const healthReporter = createFolderHealthReporter(mb, "folder.contributors");
  const paintNotice = createGitHubNoticePainter(
    noticeSlot,
    "notice folder-contributors-notice",
    mb.savedGitHubData,
  );
  /** @type {readonly unknown[]} */
  let noticeRows = [];
  let lastStatusSig = "";
  let lastTimelineSig = "";
  let lastFreshnessSig = "";
  let lastProfileBodySig = "";
  let lastProfileHeadSig = "";

  /** @returns {Record<string, string>} */
  function buildBaseDirParams() {
    const ghSnap = ghHandle?.get() ?? null;
    const trimmedQ = searchQuery.trim();
    const useClientFilter = Boolean(isGithub && trimmedQ && hasGitHubQueryMatch(ghSnap, trimmedQ));
    baseDirClientFilter = useClientFilter;
    /** @type {Record<string, string>} */
    const params = {
      window: activeWindow,
      scope: activeScope,
      sort: activeSort === "pulls" ? "commits" : activeSort,
      include_bots: includeBots ? "1" : "0",
      include_coauthors: includeCoauthors ? "1" : "0",
      limit: String(CONTRIBUTORS_PAGE_LIMIT),
      sync: "0",
    };
    if (trimmedQ && !useClientFilter) {
      params.q = trimmedQ;
    }
    return params;
  }

  function acquireDirectoryBase() {
    const params = buildBaseDirParams();
    const nextKey = JSON.stringify(params);
    if (baseDirHandle && nextKey === baseDirKey) {
      return;
    }
    loadingMore = false;
    loadMoreError = null;
    paginationSentinel.sync();
    unsubBaseDir();
    baseDirHandle?.release();
    baseDirKey = nextKey;
    baseDirHandle = mb.objects.projection({ name: "git-contributors", params });
    unsubBaseDir = baseDirHandle.subscribe(() => repaint());
  }

  async function loadNextPage() {
    const handle = baseDirHandle;
    if (disposed || loadingMore || !handle) {
      return;
    }
    const latestSnap = handle.get();
    const latestObj =
      latestSnap && typeof latestSnap === "object"
        ? /** @type {Record<string, unknown>} */ (latestSnap)
        : null;
    const nextAfter =
      typeof latestObj?.next_after === "string" && latestObj.next_after
        ? latestObj.next_after
        : null;
    if (!nextAfter) {
      return;
    }
    loadingMore = true;
    loadMoreError = null;
    paginationSentinel.sync();
    try {
      await handle.refresh({ after: nextAfter });
    } catch {
      if (!disposed && baseDirHandle === handle) {
        loadMoreError = "Could not read the next page.";
      }
    } finally {
      if (!disposed && baseDirHandle === handle) {
        loadingMore = false;
        repaint();
      }
    }
  }

  /**
   * Ensure the `"git-contributor"` detail handle matches the selected contributor's merged
   * `gitIds`, current `scope`, and `identitiesExpanded` disclosure toggle.
   *
   * @param {import("./contributors-model.js").MergedContributorRow | null} selectedRow
   */
  function syncDetailHandle(selectedRow) {
    if (!selectedRow || selectedRow.gitIds.length === 0) {
      if (detailHandle) {
        unsubDetail();
        unsubDetail = () => {};
        detailHandle.release();
        detailHandle = null;
        detailKey = "";
      }
      return;
    }
    const idParam = capDetailGitIds(selectedRow.gitIds).join(",");
    const params = {
      id: idParam,
      scope: activeScope,
      commits_limit: "10",
      include_identities: identitiesExpanded ? "1" : "0",
      sync: "0",
    };
    const nextKey = JSON.stringify(params);
    if (detailHandle && nextKey === detailKey) {
      return;
    }
    unsubDetail();
    detailHandle?.release();
    detailKey = nextKey;
    detailHandle = mb.objects.projection({ name: "git-contributor", params });
    unsubDetail = detailHandle.subscribe(() => repaint());
  }

  /**
   * Ensure the targeted `"github-contributors"` (`?login=...&recent_limit=10`) handle matches
   * the selected contributor on GitHub repositories, fetching their `recent_pulls` and profile.
   *
   * A selected contributor with no login has no page of their own to ask for: the tab's
   * standing ask names their commit first (`repaint`).
   *
   * @param {import("./contributors-model.js").MergedContributorRow | null} selectedRow
   */
  function syncTargetedGitHubHandle(selectedRow) {
    const login = isGithub && selectedRow?.login ? selectedRow.login : "";
    if (!login) {
      if (targetedGhHandle) {
        unsubTargetedGh();
        unsubTargetedGh = () => {};
        targetedGhHandle.release();
        targetedGhHandle = null;
        targetedGhLogin = "";
      }
      return;
    }
    if (targetedGhHandle && targetedGhLogin.toLowerCase() === login.toLowerCase()) {
      return;
    }
    unsubTargetedGh();
    targetedGhHandle?.release();
    targetedGhLogin = login;
    targetedGhHandle = mb.objects.projection({
      name: "github-contributors",
      params: { login, recent_limit: "10" },
    });
    unsubTargetedGh = targetedGhHandle.subscribe(() => repaint());
  }

  /** @returns {{snapshot: unknown, rows: readonly unknown[]}} */
  function collectLoadedDirectory() {
    const baseSnap = baseDirHandle?.get() ?? null;
    if (!baseSnap || typeof baseSnap !== "object") {
      return { snapshot: baseSnap, rows: [] };
    }
    const baseObj = /** @type {Record<string, unknown>} */ (baseSnap);
    const baseRows = Array.isArray(baseObj.rows) ? baseObj.rows : [];
    return { snapshot: baseSnap, rows: baseRows };
  }

  /**
   * Select a contributor row, update `#contributor=<id>`, and repaint.
   *
   * @param {string} id
   * @param {boolean} updateHistory
   */
  function selectContributor(id, updateHistory) {
    if (selectedId === id && renderedSelectedId === id) {
      return;
    }
    selectedId = id;
    if (renderedSelectedId !== id) {
      identitiesExpanded = false;
    }
    if (updateHistory && typeof mb.navigation?.open === "function") {
      void mb.navigation
        .open(
          { path: "", fragment: formatContributorFragment(id) },
          { replace: true, viewId: "contributors" },
        )
        .catch(() => {});
    }
    repaint();
  }

  /**
   * Paint a notice box when GitHub enrichment failed visibly without cached data.
   *
   * @param {import("./github-notice.js").GitHubNotice} notice
   * @param {readonly unknown[]} rawRows
   */
  function paintGitHubNotice(notice, rawRows) {
    noticeRows = rawRows;
    paintNotice(notice, ghHandle === null ? null : refreshFromNotice);
  }

  /**
   * Fetch again for the rows shown now, as the reader's own ask. It leaves the tab's
   * standing ask as it is: Retry answers a notice about a hold or a failure, and that ask
   * notices by itself the hold a reader's failed job leaves, and is put again when the
   * hold lifts. The page's Refresh is what has every row asked about again.
   */
  function refreshFromNotice() {
    const targets = collectEnrichmentTargets(noticeRows, null, { firstId: selectedId });
    return ghHandle?.refresh({
      sample_oids: [...targets.sampleOids],
      logins: [...targets.logins],
      retry: true,
    });
  }

  /**
   * Mount the status slot's mark while identities are on their way, and keep the one node
   * from answer to answer so it keeps its quiet period.
   *
   * @param {boolean} pending
   */
  function paintIdentityStatus(pending) {
    if (pending === identityMarkShown) {
      return;
    }
    identityMarkShown = pending;
    identityStatus.replaceChildren(...(pending ? [identityMark] : []));
  }

  /** @param {import("./contributors-model.js").ContributorsViewDescription["freshness"]} freshness */
  function paintFreshness(freshness) {
    const sig = JSON.stringify(freshness);
    if (sig === lastFreshnessSig) {
      return;
    }
    lastFreshnessSig = sig;
    if (freshness.updatedEpoch === null) {
      freshnessEl.hidden = true;
      freshnessEl.replaceChildren();
      return;
    }
    const age = mb.ageLabel(freshness.updatedEpoch, {
      style: "relative",
      className: "folder-contributors-freshness-age",
      tip: exactTimestampTip(mb, freshness.updatedEpoch),
    });
    freshnessEl.replaceChildren(doc.createTextNode("Updated "), age);
    freshnessEl.hidden = false;
  }

  /** @param {import("./contributors-model.js").ContributorsViewDescription} desc */
  function paintTimelineBand(desc) {
    const sig = JSON.stringify({
      summary: desc.summary,
      axis: desc.axis,
      timeline: desc.timeline,
      shallow: desc.shallow,
      shallowSince: desc.shallowSince,
      truncated: desc.truncated,
    });
    if (sig === lastTimelineSig) {
      return;
    }
    lastTimelineSig = sig;

    summaryHeading.innerHTML = headingTallyHtml(
      "Contributors",
      desc.summary.contributorsTotal > 0 ? mb.formatInteger(desc.summary.contributorsTotal) : null,
    );

    /** @type {Array<MetabrowserCountParts[number]>} */
    const statParts = [];
    if (desc.summary.contributorsActive30d > 0) {
      statParts.push(
        { number: mb.formatInteger(desc.summary.contributorsActive30d) },
        " active in 30d",
      );
    }
    if (statParts.length > 0) {
      statParts.push(" ", { separator: "·", spoken: ", " }, " ");
    }
    const commitWord = desc.summary.commitsInScope === 1 ? "commit" : "commits";
    statParts.push({ number: mb.formatInteger(desc.summary.commitsInScope) }, ` ${commitWord}`);
    if (desc.summary.timeframeLabel) {
      statParts.push(" ", { separator: "·", spoken: ", " }, " ", desc.summary.timeframeLabel);
    }

    /** @type {Array<string | Node>} */
    const statNodes = [...mb.countPartsNodes(statParts)];
    if (desc.shallow) {
      const label = desc.shallowSince
        ? `Shallow history since ${desc.shallowSince}`
        : "Shallow history";
      const badge = mb.statusBadge(label, { className: "folder-contributors-shallow-badge", doc });
      statNodes.push(badge);
    }
    if (desc.truncated) {
      const badge = mb.statusBadge("History window capped", {
        className: "folder-contributors-shallow-badge",
        doc,
      });
      statNodes.push(badge);
    }
    summaryStats.replaceChildren(...statNodes);

    const bucketCount = Math.max(1, desc.axis.bucketCount);
    root.style.setProperty("--axis-buckets", String(bucketCount));
    root.classList.toggle("folder-contributors-axis-dense", bucketCount > 60);

    const unitPlural = describeBucketUnitPlural(
      desc.axis.unit,
      desc.timeline.length,
      desc.axis.bucketStep,
      desc.timeline,
    );
    timelineCaptionEl.textContent = desc.axis.caption;
    timelineChart.setAttribute(
      "aria-label",
      `${desc.axis.caption} across ${mb.formatInteger(desc.timeline.length)} ${unitPlural}`,
    );
    const guideDensities = buildGuideDensityMap(desc.axis.ticks);
    paintTimelineBars(doc, timelineChart, desc.timeline, {
      slotClass: "folder-contributors-bucket-slot",
      barClass: "folder-contributors-bar",
      activeBarClass: "folder-contributors-bar-active",
      zeroBarClass: "folder-contributors-bar-zero",
      guideDensities,
    });
    paintTimelineAxis(doc, axisLabels, desc.axis.ticks);
    timelineBody.hidden = desc.timeline.length === 0;
  }

  /** @param {import("./contributors-model.js").ContributorsViewDescription} desc */
  function paintDirectory(desc) {
    const guideDensities = buildGuideDensityMap(desc.axis.ticks);
    const guideSig = JSON.stringify(desc.axis.ticks.merged);
    /** @type {Set<string>} */
    const activeIds = new Set();
    /** @type {HTMLLIElement[]} */
    const orderedItems = [];

    for (const row of desc.rows) {
      activeIds.add(row.id);
      let cached = rowDomCache.get(row.id);
      if (!cached || cached.avatarUrl !== row.avatarUrl) {
        cached?.li.remove();
        const li = doc.createElement("li");
        li.className = "folder-contributors-item";
        li.setAttribute("data-contributor-id", row.id);

        const anchor = doc.createElement("a");
        anchor.className = "folder-contributors-row";
        anchor.setAttribute("href", row.href);
        anchor.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (!isPlainPrimaryClick(mouse)) {
            return;
          }
          mouse.preventDefault();
          selectContributor(row.id, true);
        });

        const head = doc.createElement("div");
        head.className = "folder-contributors-row-head";

        const idGroup = doc.createElement("span");
        idGroup.className = "folder-contributors-row-identity";

        const rankEl = doc.createElement("span");
        rankEl.className = "folder-contributors-rank";

        const actorWrap = doc.createElement("span");
        actorWrap.className = "folder-contributors-actor-wrap";
        const identity = mb.actorIdentity(row.name, {
          avatar: row.avatarUrl,
          className: "folder-contributors-actor",
          loading: "eager",
        });
        actorWrap.append(identity);

        const loginWrap = doc.createElement("span");
        loginWrap.className = "folder-contributors-login-wrap";

        idGroup.append(rankEl, actorWrap, loginWrap);

        const metaEl = doc.createElement("span");
        metaEl.className = "folder-contributors-row-meta";

        head.append(idGroup, metaEl);

        const sparklineEl = doc.createElement("div");
        sparklineEl.className = "folder-contributors-row-sparkline";
        sparklineEl.setAttribute("aria-hidden", "true");

        anchor.append(head, sparklineEl);
        li.append(anchor);
        cached = {
          li,
          anchor,
          avatarUrl: row.avatarUrl,
          actorWrap,
          rankEl,
          loginWrap,
          metaEl,
          sparklineEl,
          sparkSig: "",
          metaSig: "",
        };
        rowDomCache.set(row.id, cached);
      }

      const isSelected = desc.selectedId === row.id;
      cached.anchor.setAttribute("aria-current", isSelected ? "true" : "false");
      cached.anchor.setAttribute("href", row.href);
      cached.rankEl.textContent = `#${mb.formatInteger(row.rank)}`;

      // Patch display name in place without recreating the `<img>` inside `actorWrap`!
      const nameNode = cached.actorWrap.querySelector(".actor-name");
      if (nameNode && nameNode.textContent !== row.name) {
        nameNode.textContent = row.name;
      }

      const metaSig = JSON.stringify({
        login: row.login,
        isBot: row.isBot,
        identity: row.identity,
        commits: row.commits,
        coauthoredCommits: row.coauthoredCommits,
        shareLabel: row.shareLabel,
        pulls: row.pulls,
        activeSpanLabel: row.activeSpanLabel,
        lastActiveEpoch: row.lastActiveEpoch,
        includeCoauthors: desc.includeCoauthors,
      });
      if (metaSig !== cached.metaSig) {
        cached.metaSig = metaSig;

        /** @type {Node[]} */
        const loginNodes = [];
        if (row.login) {
          const loginSpan = doc.createElement("span");
          loginSpan.className = "folder-contributors-login";
          loginSpan.textContent = `@${row.login}`;
          loginNodes.push(loginSpan);
        }
        if (row.isBot) {
          const botBadge = mb.statusBadge("Bot", { className: "folder-contributors-badge", doc });
          loginNodes.push(botBadge);
        } else if (desc.isGithub && row.identity === "unlinked") {
          const unlinkedBadge = mb.statusBadge("Unlinked", {
            className: "folder-contributors-badge",
            doc,
          });
          loginNodes.push(unlinkedBadge);
        }
        cached.loginWrap.replaceChildren(...loginNodes);

        /** @type {Node[]} */
        const metaNodes = [];
        const commitsSpan = doc.createElement("span");
        commitsSpan.className = "folder-contributors-row-commits";
        const commitWord = row.commits === 1 ? "commit" : "commits";
        /** @type {Array<MetabrowserCountParts[number]>} */
        const commitParts = [
          { number: mb.formatInteger(row.commits) },
          ` ${commitWord} (${row.shareLabel})`,
        ];
        if (desc.includeCoauthors && row.coauthoredCommits > 0) {
          commitParts.push(
            " ",
            { separator: "·", spoken: ", " },
            " ",
            { number: mb.formatInteger(row.coauthoredCommits) },
            " co-authored",
          );
        }
        commitsSpan.append(...mb.countPartsNodes(commitParts));
        metaNodes.push(commitsSpan);

        if (desc.isGithub && row.pulls && row.pulls.total > 0) {
          const pullsSpan = doc.createElement("span");
          pullsSpan.className = "folder-contributors-row-pulls";
          pullsSpan.append(
            ...mb.countPartsNodes([
              { number: mb.formatInteger(row.pulls.total) },
              row.pulls.total === 1 ? " PR" : " PRs",
              ` (${mb.formatInteger(row.pulls.merged)} merged)`,
            ]),
          );
          metaNodes.push(pullsSpan);
        }

        if (row.activeSpanLabel) {
          const spanEl = doc.createElement("span");
          spanEl.className = "folder-contributors-row-span";
          spanEl.textContent = row.activeSpanLabel;
          metaNodes.push(spanEl);
        }

        if (row.lastActiveEpoch !== null) {
          const ageEl = mb.ageLabel(row.lastActiveEpoch, {
            style: "relative",
            className: "folder-contributors-row-age",
            tip: exactTimestampTip(mb, row.lastActiveEpoch),
          });
          metaNodes.push(ageEl);
        }
        cached.metaEl.replaceChildren(...metaNodes);
      }

      const sparkSig = JSON.stringify([row.sparkline, guideSig]);
      if (sparkSig !== cached.sparkSig) {
        cached.sparkSig = sparkSig;
        paintTimelineBars(doc, cached.sparklineEl, row.sparkline, {
          slotClass: "folder-contributors-bucket-slot",
          barClass: "folder-contributors-bar",
          activeBarClass: "folder-contributors-bar-active",
          zeroBarClass: "folder-contributors-bar-zero",
          guideDensities,
        });
        cached.sparklineEl.hidden = row.sparkline.length === 0;
      }

      orderedItems.push(cached.li);
    }

    // Evict rows no longer in the directory.
    for (const [id, entry] of [...rowDomCache.entries()]) {
      if (!activeIds.has(id)) {
        entry.li.remove();
        rowDomCache.delete(id);
      }
    }

    // Reconcile list order without detaching already-in-place nodes.
    for (let i = 0; i < orderedItems.length; i++) {
      const want = orderedItems[i];
      const current = listEl.children[i] ?? null;
      if (current !== want) {
        listEl.insertBefore(want, current);
      }
    }
    while (listEl.children.length > orderedItems.length) {
      listEl.lastElementChild?.remove();
    }

    // Empty search match notice inside directory list when query matched 0 rows.
    if (desc.rows.length === 0 && desc.q.trim()) {
      const emptyItem = doc.createElement("li");
      emptyItem.className = "folder-contributors-empty";
      if (desc.pagination.hasMore && desc.pagination.clientFiltered) {
        const scanned = desc.pagination.scannedCount;
        const loadedLabel =
          scanned === 1
            ? "1 loaded contributor"
            : `first ${mb.formatInteger(scanned)} loaded contributors`;
        emptyItem.textContent = `No matches for "${desc.q.trim()}" in the ${loadedLabel}.`;
      } else {
        emptyItem.textContent = `No contributors matching "${desc.q.trim()}".`;
      }
      listEl.replaceChildren(emptyItem);
    }

    // Automatic scroll-driven server pagination.
    canLoadMore = Boolean(desc.pagination.hasMore);
    if (canLoadMore || loadingMore || loadMoreError !== null) {
      if (canLoadMore) {
        if (desc.pagination.clientFiltered) {
          const matchWord = desc.pagination.loadedCount === 1 ? "match" : "matches";
          paginationText.textContent = `Showing ${mb.formatInteger(desc.pagination.loadedCount)} ${matchWord} across first ${mb.formatInteger(desc.pagination.scannedCount)} of ${mb.formatInteger(desc.pagination.totalMatching)} contributors`;
        } else {
          paginationText.textContent = `Showing ${mb.formatInteger(desc.pagination.loadedCount)} of ${mb.formatInteger(desc.pagination.totalMatching)} contributors`;
        }
      }
      paginationRow.hidden = false;
    } else {
      paginationRow.hidden = true;
    }
    paginationSentinel.sync();
  }

  /**
   * Paint the in-app Contributor Profile detail panel while preserving the 48 px avatar `<img>`
   * DOM node across repaints whenever `avatarUrlLarge` is unchanged.
   *
   * @param {import("./contributors-model.js").ContributorProfileDescription} profile
   */
  function paintProfile(profile) {
    if (profile.status === "empty") {
      profileAside.hidden = true;
      return;
    }
    profileAside.hidden = false;
    profileAside.setAttribute("data-selected-contributor", profile.id ?? "");

    // Preserved 48px avatar via shared `mb.actorIdentity` primitive (`?s=80` for 2x crispness).
    if (!profileAvatarCache.identityEl || profileAvatarCache.avatarUrl !== profile.avatarUrlLarge) {
      const identity = mb.actorIdentity(profile.name, {
        avatar: profile.avatarUrlLarge,
        avatarSize: 48,
        className: "folder-contributors-profile-identity",
        loading: "eager",
      });
      profileAvatarCache.avatarUrl = profile.avatarUrlLarge;
      profileAvatarCache.identityEl = identity;
      profileAvatarMount.replaceChildren(identity);
    } else {
      const nameNode = profileAvatarCache.identityEl.querySelector(".actor-name");
      if (nameNode && nameNode.textContent !== profile.name) {
        nameNode.textContent = profile.name;
      }
    }

    const headSig = JSON.stringify({
      login: profile.login,
      isBot: profile.isBot,
      identity: profile.identity,
      githubProfileUrl: profile.githubProfileUrl,
    });
    if (headSig !== lastProfileHeadSig) {
      lastProfileHeadSig = headSig;
      /** @type {Node[]} */
      const subNodes = [];
      if (profile.login) {
        const handleSpan = doc.createElement("span");
        handleSpan.className = "folder-contributors-login";
        handleSpan.textContent = `@${profile.login}`;
        subNodes.push(handleSpan);
      }
      if (profile.isBot) {
        const badge = mb.statusBadge("Bot", { className: "folder-contributors-badge", doc });
        subNodes.push(badge);
      } else if (isGithub && profile.identity === "unlinked") {
        const badge = mb.statusBadge("Unlinked", { className: "folder-contributors-badge", doc });
        subNodes.push(badge);
      }
      profileSubEl.replaceChildren(...subNodes);
      profileSubEl.hidden = subNodes.length === 0;

      if (profile.githubProfileUrl) {
        const ghLink = doc.createElement("a");
        ghLink.className = "folder-contributors-github-link";
        ghLink.setAttribute("href", profile.githubProfileUrl);
        ghLink.setAttribute("target", "_blank");
        ghLink.setAttribute("rel", "noopener noreferrer");
        ghLink.setAttribute("data-web-view", "open");
        ghLink.textContent = "View profile on GitHub";
        profileGithubLinkSlot.replaceChildren(ghLink);
        profileGithubLinkSlot.hidden = false;
      } else {
        profileGithubLinkSlot.replaceChildren();
        profileGithubLinkSlot.hidden = true;
      }
    }

    const bodySig = JSON.stringify({
      id: profile.id,
      status: profile.status,
      errorMessage: profile.errorMessage,
      bio: profile.bio,
      facts: profile.facts,
      identities: profile.identities,
      identitiesExpanded,
      metrics: profile.metrics,
      areas: profile.areas,
      recentCommits: profile.recentCommits,
      recentPulls: profile.recentPulls,
    });
    if (bodySig === lastProfileBodySig) {
      return;
    }
    lastProfileBodySig = bodySig;

    /** @type {Node[]} */
    const sections = [];

    if (profile.bio) {
      const bioP = doc.createElement("p");
      bioP.className = "folder-contributors-bio";
      bioP.textContent = profile.bio;
      sections.push(bioP);
    }

    // GitHub profile facts.
    /** @type {HTMLLIElement[]} */
    const factItems = [];
    /** @param {string} label @param {string | Node} value */
    const addFact = (label, value) => {
      const li = doc.createElement("li");
      li.className = "folder-contributors-fact-item";
      const lbl = doc.createElement("span");
      lbl.className = "folder-contributors-fact-label";
      lbl.textContent = `${label}:`;
      const val = doc.createElement("span");
      val.className = "folder-contributors-fact-value";
      if (typeof value === "string") {
        val.textContent = value;
      } else {
        val.append(value);
      }
      li.append(lbl, val);
      factItems.push(li);
    };
    if (profile.facts.company) {
      addFact("Company", profile.facts.company);
    }
    if (profile.facts.location) {
      addFact("Location", profile.facts.location);
    }
    if (profile.facts.website) {
      const webLink = doc.createElement("a");
      webLink.className = "folder-contributors-fact-link";
      webLink.setAttribute("href", profile.facts.website.url);
      webLink.setAttribute("target", "_blank");
      webLink.setAttribute("rel", "noopener noreferrer");
      webLink.textContent = profile.facts.website.label;
      addFact("Website", webLink);
    }
    if (profile.facts.memberSince) {
      addFact("Member since", profile.facts.memberSince);
    }
    if (profile.facts.publicRepos !== null) {
      addFact("Public repos", mb.formatInteger(profile.facts.publicRepos));
    }
    if (profile.facts.followers !== null) {
      addFact("Followers", mb.formatInteger(profile.facts.followers));
    }
    if (factItems.length > 0) {
      const factsList = doc.createElement("ul");
      factsList.className = "folder-contributors-facts";
      factsList.append(...factItems);
      sections.push(factsList);
    }

    // Collapsible Merged Git Identities disclosure (triggers `include_identities=1` on open).
    if (profile.identities.gitIds.length > 0) {
      const idSection = doc.createElement("div");
      idSection.className = "folder-contributors-profile-section folder-contributors-identities";
      const idToggleId = `${instanceId}-identities-toggle`;
      const idBodyId = `${instanceId}-identities-body`;
      const idHeading = doc.createElement("h2");
      idHeading.className = "section-heading folder-contributors-identities-heading";
      const toggle = doc.createElement("button");
      toggle.type = "button";
      toggle.id = idToggleId;
      toggle.className =
        "section-disclosure-trigger disclosure-toggle folder-contributors-identities-toggle";
      toggle.setAttribute("aria-expanded", identitiesExpanded ? "true" : "false");
      toggle.setAttribute("aria-controls", idBodyId);
      toggle.textContent = profile.identities.label;
      toggle.addEventListener("click", () => {
        identitiesExpanded = !identitiesExpanded;
        repaint();
      });
      idHeading.append(toggle);
      const idBody = doc.createElement("div");
      idBody.id = idBodyId;
      idBody.className = "folder-contributors-identities-body";
      idBody.hidden = !identitiesExpanded;
      if (identitiesExpanded) {
        const list = doc.createElement("ul");
        list.className = "folder-contributors-identities-list";
        if (profile.identities.status === "ready") {
          for (const item of profile.identities.items) {
            const li = doc.createElement("li");
            li.className = "folder-contributors-identity-item";
            const who = doc.createElement("span");
            who.textContent = item.email ? `${item.name} <${item.email}>` : item.name;
            const cnt = doc.createElement("span");
            cnt.append(
              ...mb.countPartsNodes([
                { number: mb.formatInteger(item.commits) },
                item.commits === 1 ? " commit" : " commits",
              ]),
            );
            li.append(who, cnt);
            list.append(li);
          }
        } else if (profile.identities.status === "loading") {
          const loading = mb.createLoadingProgress("missing", "Loading Git author identities");
          const li = doc.createElement("li");
          li.append(loading);
          list.append(li);
        }
        if (profile.identities.status === "unavailable") {
          const note = doc.createElement("p");
          note.className = "folder-contributors-note";
          note.textContent = "Git author identities are unavailable.";
          idBody.append(note);
        } else {
          idBody.append(list);
        }
      }
      idSection.append(idHeading, idBody);
      sections.push(idSection);
    }

    // Contribution metrics summary.
    const metricsSection = doc.createElement("div");
    metricsSection.className = "folder-contributors-profile-section";
    const metricsHeading = doc.createElement("h2");
    metricsHeading.className = "section-heading folder-contributors-profile-heading";
    metricsHeading.textContent = "Contributions";
    const metricsGrid = doc.createElement("div");
    metricsGrid.className = "folder-contributors-metrics-grid";

    /** @param {string} label @param {readonly (string | Node)[]} valueNodes */
    const addMetric = (label, valueNodes) => {
      const box = doc.createElement("div");
      box.className = "folder-contributors-metric";
      const lbl = doc.createElement("span");
      lbl.className = "folder-contributors-metric-label";
      lbl.textContent = label;
      const val = doc.createElement("span");
      val.className = "folder-contributors-metric-value";
      val.append(...valueNodes);
      box.append(lbl, val);
      metricsGrid.append(box);
    };

    /** @type {Array<MetabrowserCountParts[number]>} */
    const commitMetricParts = [
      { number: mb.formatInteger(profile.metrics.commitsScope) },
      ` (${profile.metrics.shareLabel})`,
    ];
    if (
      profile.metrics.commitsDefault !== null &&
      profile.metrics.commitsAll !== null &&
      profile.metrics.commitsAll !== profile.metrics.commitsDefault
    ) {
      commitMetricParts.push(
        " ",
        { separator: "·", spoken: ", " },
        " ",
        { number: mb.formatInteger(profile.metrics.commitsAll) },
        " all",
      );
    }
    addMetric("Commits", mb.countPartsNodes(commitMetricParts));

    if (profile.metrics.coauthoredCommits > 0) {
      addMetric(
        "Co-authored",
        mb.countPartsNodes([{ number: mb.formatInteger(profile.metrics.coauthoredCommits) }]),
      );
    }

    if (profile.metrics.pulls) {
      addMetric(
        "Pull requests",
        mb.countPartsNodes([
          { number: mb.formatInteger(profile.metrics.pulls.open) },
          " open ",
          { separator: "·", spoken: ", " },
          " ",
          { number: mb.formatInteger(profile.metrics.pulls.merged) },
          " merged",
          ...(profile.metrics.pulls.closed > 0
            ? [
                " ",
                { separator: "·", spoken: ", " },
                " ",
                { number: mb.formatInteger(profile.metrics.pulls.closed) },
                " closed",
              ]
            : []),
        ]),
      );
    }

    if (profile.metrics.issues && profile.metrics.issues.total > 0) {
      addMetric(
        "Issues",
        mb.countPartsNodes([
          { number: mb.formatInteger(profile.metrics.issues.open) },
          " open ",
          { separator: "·", spoken: ", " },
          " ",
          { number: mb.formatInteger(profile.metrics.issues.closed) },
          " closed",
        ]),
      );
    }

    if (profile.metrics.firstCommitLabel) {
      addMetric("First commit", [doc.createTextNode(profile.metrics.firstCommitLabel)]);
    }
    if (profile.metrics.lastCommitLabel) {
      /** @type {Node[]} */
      const latestNodes = [doc.createTextNode(profile.metrics.lastCommitLabel)];
      if (profile.metrics.lastActiveEpoch !== null) {
        latestNodes.push(
          doc.createTextNode(" "),
          mb.ageLabel(profile.metrics.lastActiveEpoch, {
            style: "relative",
            className: "folder-contributors-profile-age",
            tip: exactTimestampTip(mb, profile.metrics.lastActiveEpoch),
          }),
        );
      }
      addMetric("Latest commit", latestNodes);
    }

    metricsSection.append(metricsHeading, metricsGrid);
    sections.push(metricsSection);

    // Detail error or loading progress for Areas + Recent Commits.
    if (profile.status === "error") {
      const errBox = doc.createElement("div");
      errBox.className = "notice folder-contributors-notice";
      errBox.setAttribute("data-severity", "error");
      errBox.setAttribute("role", "alert");
      const msg = doc.createElement("span");
      msg.textContent = profile.errorMessage ?? "Could not load contributor details.";
      errBox.append(msg);
      if (profile.errorRetryable && detailHandle) {
        const retryBtn = doc.createElement("button");
        retryBtn.type = "button";
        retryBtn.className = "btn";
        retryBtn.textContent = "Retry";
        retryBtn.addEventListener("click", () => {
          void detailHandle?.refresh().catch(() => {});
        });
        errBox.append(retryBtn);
      }
      sections.push(errBox);
    } else if (profile.status === "loading") {
      const loading = mb.createLoadingProgress("missing", "Loading contributor profile");
      sections.push(loading);
    } else {
      // Top Touched Areas.
      if (profile.areas.items.length > 0 || profile.areas.unavailableReason) {
        const areasSection = doc.createElement("div");
        areasSection.className = "folder-contributors-profile-section";
        const areasHeading = doc.createElement("h2");
        areasHeading.className = "section-heading folder-contributors-profile-heading";
        areasHeading.innerHTML = headingTallyHtml(
          "Top Touched Areas",
          profile.areas.items.length > 0 ? mb.formatInteger(profile.areas.items.length) : null,
        );
        areasSection.append(areasHeading);

        if (profile.areas.items.length > 0) {
          const areasList = doc.createElement("ul");
          areasList.className = "folder-contributors-areas-list";
          for (const area of profile.areas.items) {
            const li = doc.createElement("li");
            li.className = "folder-contributors-area-row";
            li.setAttribute(
              "data-tip-text",
              `${area.path}: ${mb.formatInteger(area.commits)} ${area.commits === 1 ? "commit" : "commits"} (${area.sharePct}%)`,
            );
            const pathSpan = doc.createElement("span");
            pathSpan.className = "folder-contributors-area-path";
            pathSpan.textContent = area.path;
            const track = doc.createElement("span");
            track.className = "folder-contributors-area-track";
            track.setAttribute("aria-hidden", "true");
            const fill = doc.createElement("span");
            fill.className = "folder-contributors-area-fill";
            fill.style.setProperty("--area-width", `${area.barPct}%`);
            track.append(fill);
            const countSpan = doc.createElement("span");
            countSpan.className = "folder-contributors-area-count";
            countSpan.textContent = `${area.sharePct}%`;
            li.append(pathSpan, track, countSpan);
            areasList.append(li);
          }
          areasSection.append(areasList);
        }
        if (profile.areas.truncated) {
          const note = doc.createElement("p");
          note.className = "folder-contributors-note";
          note.textContent = `Based on the most recent ${mb.formatInteger(profile.areas.commitsScanned)} commits.`;
          areasSection.append(note);
        } else if (profile.areas.unavailableReason) {
          const note = doc.createElement("p");
          note.className = "folder-contributors-note";
          note.textContent = "Touched areas are unavailable for this history window.";
          areasSection.append(note);
        }
        sections.push(areasSection);
      }

      // Recent Commits linking to `/commit/<sha>` via shared `renderDigestLinkRow`.
      if (profile.recentCommits.length > 0) {
        const commitsSection = doc.createElement("div");
        commitsSection.className = "folder-contributors-profile-section";
        const commitsHeading = doc.createElement("h2");
        commitsHeading.className = "section-heading folder-contributors-profile-heading";
        commitsHeading.innerHTML = headingTallyHtml(
          "Recent Commits",
          mb.formatInteger(profile.recentCommits.length),
        );
        const commitsList = doc.createElement("ul");
        commitsList.className = "pulse-digest-list folder-contributors-links-list";
        for (const commit of profile.recentCommits) {
          const shaEl = doc.createElement("code");
          shaEl.className = "git-commit-sha";
          shaEl.textContent = commit.shortId;
          commitsList.append(
            renderDigestLinkRow(mb, doc, {
              href: commit.href,
              itemClassName: "pulse-digest-item folder-contributors-link-item",
              rowClassName: "folder-contributors-commit-row",
              title: commit.title,
              titleClassName: "folder-contributors-commit-title",
              ageClassName: "folder-contributors-commit-age",
              updatedEpoch: commit.updatedEpoch,
              leadNodes: [shaEl],
            }),
          );
        }
        commitsSection.append(commitsHeading, commitsList);
        sections.push(commitsSection);
      }
    }

    // Recent Pull Requests linking to `/pull/<n>` via shared `renderDigestLinkRow`.
    if (profile.recentPulls.length > 0) {
      const pullsSection = doc.createElement("div");
      pullsSection.className = "folder-contributors-profile-section";
      const pullsHeading = doc.createElement("h2");
      pullsHeading.className = "section-heading folder-contributors-profile-heading";
      pullsHeading.innerHTML = headingTallyHtml(
        "Recent Pull Requests",
        mb.formatInteger(profile.recentPulls.length),
      );
      const pullsList = doc.createElement("ul");
      pullsList.className = "pulse-digest-list folder-contributors-links-list";
      for (const pr of profile.recentPulls) {
        const stateEl = doc.createElement("span");
        stateEl.className = `folder-contributors-pr-state folder-contributors-pr-state-${pr.state}`;
        stateEl.textContent = pr.state;
        const numEl = doc.createElement("span");
        numEl.className = "folder-contributors-pr-number";
        numEl.textContent = `#${mb.formatInteger(pr.number)}`;
        /** @type {Node[]} */
        const trailNodes = [];
        if (pr.readiness) {
          const cue = doc.createElement("span");
          cue.className = `folder-contributors-readiness folder-contributors-readiness-${pr.readiness.tone}`;
          cue.textContent = pr.readiness.label;
          trailNodes.push(cue);
        }
        pullsList.append(
          renderDigestLinkRow(mb, doc, {
            href: pr.href,
            itemClassName: "pulse-digest-item folder-contributors-link-item",
            rowClassName: "folder-contributors-pr-row",
            title: pr.title,
            titleClassName: "folder-contributors-pr-title",
            ageClassName: "folder-contributors-pr-age",
            updatedEpoch: pr.updatedEpoch,
            leadNodes: [stateEl, numEl],
            trailNodes,
          }),
        );
      }
      pullsSection.append(pullsHeading, pullsList);
      sections.push(pullsSection);
    }

    // Recent Issues linking to `/issue/<n>` via shared `renderDigestLinkRow`.
    if (profile.recentIssues.length > 0) {
      const issuesSection = doc.createElement("div");
      issuesSection.className = "folder-contributors-profile-section";
      const issuesHeading = doc.createElement("h2");
      issuesHeading.className = "section-heading folder-contributors-profile-heading";
      issuesHeading.innerHTML = headingTallyHtml(
        "Recent Issues",
        mb.formatInteger(profile.recentIssues.length),
      );
      const issuesList = doc.createElement("ul");
      issuesList.className = "pulse-digest-list folder-contributors-links-list";
      for (const issue of profile.recentIssues) {
        const stateEl = doc.createElement("span");
        stateEl.className = `folder-contributors-issue-state folder-contributors-issue-state-${issue.displayState}`;
        stateEl.textContent =
          issue.displayState === "not_planned" ? "not planned" : issue.displayState;
        const numEl = doc.createElement("span");
        numEl.className = "folder-contributors-pr-number";
        numEl.textContent = `#${mb.formatInteger(issue.number)}`;
        issuesList.append(
          renderDigestLinkRow(mb, doc, {
            href: issue.href,
            itemClassName: "pulse-digest-item folder-contributors-link-item",
            rowClassName: "folder-contributors-pr-row",
            title: issue.title,
            titleClassName: "folder-contributors-pr-title",
            ageClassName: "folder-contributors-pr-age",
            updatedEpoch: issue.updatedEpoch,
            leadNodes: [stateEl, numEl],
          }),
        );
      }
      issuesSection.append(issuesHeading, issuesList);
      sections.push(issuesSection);
    }

    // Handoff to the Activity (`Y`) tab pre-filtered to this contributor.
    if (profile.id) {
      const actionsSection = doc.createElement("div");
      actionsSection.className =
        "folder-contributors-profile-section folder-contributors-profile-actions";
      const activityFragment = `activity&actor=${encodeURIComponent(profile.id)}`;
      const activityLink = doc.createElement("a");
      activityLink.className = "btn folder-contributors-activity-link";
      activityLink.setAttribute("href", `/view/#${activityFragment}`);
      activityLink.textContent = "View all in Activity";
      activityLink.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        if (typeof mb.navigation?.open === "function") {
          mouse.preventDefault();
          void mb.navigation.open({ path: "", fragment: activityFragment }, { viewId: "activity" });
        }
      });
      actionsSection.append(activityLink);
      sections.push(actionsSection);
    }

    profileBody.replaceChildren(...sections);
  }

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen ||
      (typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true);
    const { snapshot: dirSnap, rows: rawRows } = collectLoadedDirectory();
    const ghSnap = ghHandle?.get() ?? null;
    const gitError =
      baseDirHandle?.error() ?? (baseDirHandle?.freshness() === "error" ? true : null);
    const ghError = ghHandle
      ? (ghHandle.error() ?? (ghHandle.freshness() === "error" ? true : null))
      : null;

    // The tab's standing ask for the identities its rows lack, the selected contributor's
    // first so the capped batch always names the row the reader chose.
    if (identityAsk && !pinStale && rawRows.length > 0) {
      identityAsk.want(collectEnrichmentTargets(rawRows, ghSnap, { firstId: selectedId }), {
        inView,
      });
    }

    const desc = describeContributorsView(
      dirSnap,
      ghSnap,
      {
        window: activeWindow,
        scope: activeScope,
        sort: activeSort,
        q: searchQuery,
        includeBots,
        includeCoauthors,
        selectedId,
      },
      {
        isGithub,
        accumulatedRows: rawRows,
        clientFilterQuery: baseDirClientFilter,
        formatInteger: mb.formatInteger,
        gitError,
        ghError,
        // Read after the ask above, so the paint that sent it already says it is on its way.
        githubInFlight: ghHandle !== null && mb.refreshWork(ghHandle, ghSnap).state === "in_flight",
        pinStale,
      },
    );

    paintChoiceGroups(desc.defaultBranch);
    paintChecks();
    activeSort = desc.sort;
    paintSortMenu();

    paintFreshness(desc.freshness);
    paintGitHubNotice(desc.githubNotice, rawRows);
    paintIdentityStatus(desc.identitiesPending);

    if (desc.status === "not_repo") {
      healthReporter.update(null, { isGithub: false });
    } else {
      const targetedObj =
        targetedGhHandle?.get() && typeof targetedGhHandle.get() === "object"
          ? /** @type {Record<string, unknown>} */ (targetedGhHandle.get())
          : null;
      const targetedError = targetedGhHandle
        ? (targetedGhHandle.error() ?? (targetedGhHandle.freshness() === "error" ? true : null))
        : null;
      const targetedHealth =
        isGithub && targetedGhHandle
          ? describeFolderGitHubState(targetedObj, {
              isGithub,
              pinStale,
              hasLocalData: true,
              hasCachedData: targetedObj?.state === "current" || targetedObj?.state === "stale",
              error: targetedError,
              fallbackText: "Could not load GitHub contributor profiles.",
            }).health
          : null;
      healthReporter.update(pickWorstFolderHealth(desc.githubHealth, targetedHealth), {
        isGithub,
        refreshing: desc.freshness.refreshing,
      });
    }

    if (desc.status === "loading") {
      layoutEl.hidden = true;
      if (lastStatusSig !== "loading") {
        lastStatusSig = "loading";
        const loading = mb.createLoadingProgress("missing", "Loading contributors");
        loading.classList.add("folder-contributors-loading");
        stateSlot.replaceChildren(loading);
      }
      stateSlot.hidden = false;
      return;
    }

    if (desc.status === "not_repo" || desc.status === "empty") {
      layoutEl.hidden = true;
      const sig = desc.status;
      if (lastStatusSig !== sig) {
        lastStatusSig = sig;
        const empty = doc.createElement("p");
        empty.className = "folder-contributors-empty";
        empty.textContent =
          desc.status === "not_repo"
            ? "This folder is not a Git repository."
            : "No commits yet in this repository.";
        stateSlot.replaceChildren(empty);
      }
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    if (desc.status === "error") {
      layoutEl.hidden = true;
      const sig = JSON.stringify(["error", desc.errorMessage, desc.errorRetryable]);
      if (lastStatusSig !== sig) {
        lastStatusSig = sig;
        const alert = doc.createElement("div");
        alert.className = "notice folder-contributors-notice";
        alert.setAttribute("data-severity", "error");
        alert.setAttribute("role", "alert");
        const msg = doc.createElement("span");
        msg.textContent = desc.errorMessage ?? "Could not load contributors.";
        alert.append(msg);
        if (desc.errorRetryable && baseDirHandle) {
          const retry = doc.createElement("button");
          retry.type = "button";
          retry.className = "btn";
          retry.textContent = "Retry";
          retry.addEventListener("click", () => {
            void baseDirHandle?.refresh().catch(() => {});
          });
          alert.append(retry);
        }
        stateSlot.replaceChildren(alert);
      }
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    lastStatusSig = "";
    stateSlot.hidden = true;
    stateSlot.replaceChildren();
    layoutEl.hidden = false;

    paintTimelineBand(desc);
    paintDirectory(desc);

    // Preserve unresolved explicit selections (such as `#contributor=gh:<login>` before GitHub
    // enrichment or pagination arrives), while letting `null` or matched `git:<hash>` selections
    // upgrade to the canonical merged contributor ID.
    const matchedSelectedRow = selectedId
      ? resolveSelectedContributor(desc.rows, selectedId)
      : null;
    if (desc.selectedRow && (selectedId === null || matchedSelectedRow !== null)) {
      selectedId = desc.selectedRow.id;
    }
    // Always close the opt-in identities disclosure when the rendered contributor changes
    // (including fallback across filter/window updates) so `include_identities=1` is never
    // requested for a fallback person without an explicit click.
    const nextRenderedId = desc.selectedRow?.id ?? null;
    if (renderedSelectedId !== null && nextRenderedId !== renderedSelectedId) {
      identitiesExpanded = false;
    }
    renderedSelectedId = nextRenderedId;
    syncDetailHandle(desc.selectedRow);
    syncTargetedGitHubHandle(desc.selectedRow);

    const detailSnap = detailHandle?.get() ?? null;
    const detailError = detailHandle
      ? (detailHandle.error() ?? (detailHandle.freshness() === "error" ? true : null))
      : null;
    const detailLoading = Boolean(
      detailHandle &&
        (detailHandle.freshness() === "pending" || detailHandle.freshness() === "absent") &&
        detailSnap === null,
    );
    const targetedSnap = targetedGhHandle?.get() ?? ghSnap;
    const profileDesc = describeContributorProfile(desc.selectedRow, detailSnap, targetedSnap, {
      shortCommit: mb.shortCommit,
      formatInteger: mb.formatInteger,
      detailLoading,
      detailError,
      identitiesExpanded,
    });
    paintProfile(profileDesc);

    resolveInitial();
  }

  // ── Counterpart URL switching while active ────────────────────────────
  /** @param {boolean} active */
  const handleActiveChange = (active) => {
    if (disposed) {
      return;
    }
    const cameIntoView = active && !inView;
    inView = active;
    if (cameIntoView) {
      // Coming into view, the tab asks afresh as the page the reader is looking at: what
      // a background ask was refused, or a commit pushed since, is asked for again.
      forgetEnrichment();
      repaint();
      paginationSentinel.sync();
    }
    const slot = findCounterpartSlot();
    if (!slot || typeof mb.mountCounterpart !== "function") {
      return;
    }
    if (active) {
      claimedCounterpart = true;
      void mb.mountCounterpart(slot, currentPathname(), { view: "contributors" });
    } else if (claimedCounterpart) {
      claimedCounterpart = false;
      void mb.mountCounterpart(slot, currentPathname(), { releaseView: "contributors" });
    }
  };
  const unsubActive =
    typeof mb.viewState?.subscribeActive === "function"
      ? mb.viewState.subscribeActive(container, handleActiveChange)
      : () => {};

  let suspended = false;
  let pinChangedWhileSuspended = false;

  function isHostSuspendedOrDetached() {
    if (suspended || container.isConnected === false) {
      return true;
    }
    if (typeof container.closest === "function") {
      try {
        if (
          container.closest(
            '[data-surface-state="suspended"], [data-surface-state="staged"], [inert]',
          ) !== null
        ) {
          return true;
        }
      } catch {
        // Minimal DOM stubs may not support complex closest() selectors.
      }
    }
    return false;
  }

  // ── Live fragment handoff & pin-changed listener ──────────────────────
  /** @param {Event} event */
  const onNavigationFragment = (event) => {
    if (disposed || isHostSuspendedOrDetached()) {
      return;
    }
    const detail = /** @type {CustomEvent<{target?: {path?: string, fragment?: string}}>} */ (event)
      .detail;
    const target = detail?.target;
    if (!target || (target.path || "") !== "") {
      return;
    }
    const nextId = parseContributorFragment(target.fragment);
    if (nextId && nextId !== selectedId) {
      selectedId = nextId;
      identitiesExpanded = false;
      repaint();
    }
  };
  const onPinChanged = () => {
    if (disposed) {
      return;
    }
    if (isHostSuspendedOrDetached()) {
      pinChangedWhileSuspended = true;
      return;
    }
    pinChangedEventSeen = true;
    repaint();
  };
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("metabrowser:navigation-fragment", onNavigationFragment);
    window.addEventListener("metabrowser:pin-changed", onPinChanged);
  }

  acquireDirectoryBase();
  if (!settledSheets.has(doc)) {
    await stylesReady;
  }
  container.replaceChildren(root);
  repaint();

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let readyTimer;
  const ready = Promise.all([
    stylesReady,
    Promise.race([
      initialSettled,
      new Promise((resolve) => {
        readyTimer = setTimeout(resolve, FIRST_PAINT_WAIT_MS);
      }),
    ]),
  ]).then(() => {
    clearTimeout(readyTimer);
  });

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    healthReporter.dispose();
    lastStatusSig = "";
    clearTimeout(readyTimer);
    if (searchDebounceTimer !== null) {
      clearTimeout(searchDebounceTimer);
      searchDebounceTimer = null;
    }
    resolveInitial();
    unbindToolbarControls();
    unsubActive();
    if (claimedCounterpart) {
      claimedCounterpart = false;
      const slot = findCounterpartSlot();
      if (
        slot &&
        slot.isConnected !== false &&
        currentPathname() === mountedPagePath &&
        typeof mb.mountCounterpart === "function"
      ) {
        void mb.mountCounterpart(slot, mountedPagePath, { releaseView: "contributors" });
      }
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:navigation-fragment", onNavigationFragment);
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    loadingMore = false;
    canLoadMore = false;
    loadMoreError = null;
    paginationSentinel.dispose();
    unsubBaseDir();
    baseDirHandle?.release();
    baseDirHandle = null;
    unsubDetail();
    detailHandle?.release();
    detailHandle = null;
    unsubTargetedGh();
    targetedGhHandle?.release();
    targetedGhHandle = null;
    unsubSavedData();
    unsubGh();
    ghHandle?.release();
    rowDomCache.clear();
    profileAvatarCache.avatarUrl = null;
    profileAvatarCache.identityEl = null;
    mb.tooltip?.hide?.(container);
  }

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    mb.tooltip?.hide?.(container);
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    if (pinChangedWhileSuspended) {
      pinChangedWhileSuspended = false;
      pinChangedEventSeen = true;
      repaint();
    }
    paginationSentinel.sync();
  }

  return Object.freeze({
    ready,
    async refresh() {
      if (disposed) {
        return false;
      }
      /** @type {Promise<unknown>[]} */
      const jobs = [];
      if (baseDirHandle) {
        jobs.push(baseDirHandle.refresh().catch(() => undefined));
      }
      if (detailHandle) {
        jobs.push(detailHandle.refresh().catch(() => undefined));
      }
      if (identityAsk) {
        const { rows } = collectLoadedDirectory();
        // The Refresh names the first rows only. Once it is answered the tab's standing
        // ask is put again, by the paint below, for what it names of the rows past them.
        jobs.push(
          identityAsk.refreshForReader(
            collectEnrichmentTargets(rows, null, { firstId: selectedId }),
          ),
        );
      }
      if (targetedGhHandle && targetedGhLogin) {
        jobs.push(
          targetedGhHandle
            .refresh({ logins: [targetedGhLogin], retry: true })
            .catch(() => undefined),
        );
      }
      await Promise.all(jobs);
      if (!disposed) {
        repaint();
      }
      return true;
    },
    suspend,
    resume,
    dispose,
  });
}
