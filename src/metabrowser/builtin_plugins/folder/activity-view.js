// Lazy-loaded `Activity` (`Y`) root folder view: 3-band repository activity surface.
//
// Band 1: Pulse Summary (KPI strip, PR/Issue velocity bars, clickable commit-cadence
//         histogram, and 7-bar Mon–Sun weekday chart).
// Band 2: Collapsible Releases (with lazy KPress-sanitized release notes & pin-to-tag,
//         falling back to local Git tags offline) & Active Branches (enriched with linked
//         PR chips & pin-to-branch).
// Band 3: Unified News Feed mounted on `mb.objects.mountList` (kind filter chips with exact
//         pre-kind counts, honest source coverage bar, day-grouped rows, inline clumped
//         member expansion via `/api/updates/item`, keyboard navigation, and `Load more`).
//
// Loads `activity.css` on demand, routes `.view-header-end[data-counterpart]` to
// `view: "activity"` while active, preserves avatar `<img>` nodes across repaints, and
// wires into the shell's single navigation Refresh (`refresh() => Promise<true>`).

import {
  ACTIVITY_CHURN_WINDOWS,
  ACTIVITY_DEFAULT_WINDOW,
  ACTIVITY_FEED_PAGE_LIMIT,
  ACTIVITY_WINDOWS,
  describeActivityView,
  describeFeedRow,
  extractActiveBranchNames,
  findActivityKindGroup,
  formatActivityFragment,
  formatLocalDaySection,
  isActivityWindow,
  parseActivityFragment,
  parseUtcEpochSeconds,
  safeHttpUrl,
  safeRelativeHref,
} from "./activity-model.js";
import {
  describeBucketUnitPlural,
  paintTimelineBars,
  renderTimelineAxis,
  renderTimelineCaption,
} from "./pulse-timeline-chart.js";

const FIRST_PAINT_WAIT_MS = 100;
let activityInstanceSequence = 0;
let releaseNotesIdSequence = 0;

/** @type {WeakMap<Document, Promise<void>>} */
const loadedSheets = new WeakMap();

/**
 * Load `activity.css` once per document without adding any bytes to startup or to folders
 * that never open the Activity tab. Resolves immediately in browserless fake documents
 * whose `<link>` elements do not implement stylesheet loading (`!("sheet" in link)`).
 *
 * @param {Document} doc
 * @returns {Promise<void>}
 */
export function ensureActivityStyles(doc) {
  let pending = loadedSheets.get(doc);
  if (!pending) {
    const href = new URL("./activity.css", import.meta.url).href;
    if (typeof doc.querySelector === "function" && doc.querySelector(`link[href="${href}"]`)) {
      pending = Promise.resolve();
    } else if (!doc.head || typeof doc.createElement !== "function") {
      pending = Promise.resolve();
    } else {
      const link = doc.createElement("link");
      link.rel = "stylesheet";
      link.href = href;
      if (!("sheet" in link)) {
        doc.head.append(link);
        pending = Promise.resolve();
      } else {
        pending = new Promise((resolve) => {
          link.addEventListener("load", () => resolve(), { once: true });
          link.addEventListener("error", () => resolve(), { once: true });
          doc.head.append(link);
        });
      }
    }
    loadedSheets.set(doc, pending);
  }
  return pending;
}

/** @param {string} value @returns {string} */
function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/**
 * Format an exact local-time tooltip string for an age label when `mb.formatTimestamp` is present.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {number | null | undefined} epochSeconds
 * @returns {string | undefined}
 */
function exactTimestampTip(mb, epochSeconds) {
  if (typeof epochSeconds !== "number" || !Number.isFinite(epochSeconds)) {
    return undefined;
  }
  if (typeof mb.formatTimestamp !== "function") {
    return undefined;
  }
  const formatted = mb.formatTimestamp(epochSeconds);
  return formatted || undefined;
}

/**
 * Format a heading with the design system's exact `.heading-tally` sequence
 * (docs/design-system.md, "Heading Tallies").
 *
 * @param {string} label
 * @param {string | null} figure
 * @returns {string}
 */
function headingTallyHtml(label, figure) {
  const safeLabel = escapeHtml(label);
  if (!figure) {
    return `<span>${safeLabel}</span>`;
  }
  const safeFigure = escapeHtml(figure);
  return (
    `<span>${safeLabel}</span>` +
    `<span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${safeFigure}</span></span>`
  );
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
 * Switch to a main navigation tab (`git` or `pulls`) or open an internal route cleanly.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {"git" | "pulls"} tabId
 * @param {string | null} fallbackHref
 * @param {Document} doc
 */
function openMainSurface(mb, tabId, fallbackHref, doc) {
  if (fallbackHref && typeof mb.navigation?.openRoute === "function") {
    if (mb.navigation.openRoute(fallbackHref)) {
      return;
    }
  }
  const btn =
    typeof doc.querySelector === "function"
      ? doc.querySelector(`.nav-tab-bar .tab-btn[data-tab="${tabId}"]`)
      : null;
  if (btn && typeof (/** @type {HTMLElement} */ (btn).click) === "function") {
    /** @type {HTMLElement} */ (btn).click();
  }
}

/**
 * Register `"event"` and `"update"` wide-row views on *store* once so `mb.objects.mountList`
 * paints Band 3 feed rows with preserved avatar `<img>` DOM nodes across repaints.
 *
 * @param {MetabrowserPublicSdk} mb
 */
function ensureFeedObjectViews(mb) {
  const store = mb.objects;
  if (!store || typeof store.registerView !== "function") {
    return;
  }
  /** @param {MetabrowserObjectRowFrame} frame @param {import("./activity-model.js").ActivityFeedRowDescription} initial */
  const paintRow = (frame, initial) => {
    const doc = frame.element.ownerDocument ?? document;

    const iconEl = doc.createElement("span");
    iconEl.className = "folder-activity-feed-icon";
    iconEl.setAttribute("aria-hidden", "true");

    const titleText = doc.createElement("span");
    titleText.className = "folder-activity-feed-title";

    const pillEl = doc.createElement("span");
    pillEl.className = "folder-activity-feed-pill";
    pillEl.hidden = true;

    const actorSlot = doc.createElement("span");
    actorSlot.className = "folder-activity-feed-actor-slot";
    actorSlot.hidden = true;

    const badgeEl = doc.createElement("span");
    badgeEl.className = "file-header-badge folder-activity-kind-badge";

    const detailEl = doc.createElement("span");
    detailEl.className = "folder-activity-feed-detail";
    detailEl.hidden = true;

    const ageSlot = doc.createElement("span");
    ageSlot.className = "folder-activity-feed-age";

    frame.slots.lead.replaceChildren(iconEl);
    frame.slots.title.replaceChildren(titleText, pillEl);
    frame.slots.meta.replaceChildren(actorSlot, badgeEl, detailEl);
    frame.slots.trail.replaceChildren(ageSlot);

    /** @type {string | null} */
    let mountedAvatarUrl = null;
    /** @type {HTMLElement | null} */
    let actorIdentityEl = null;
    let lastIcon = "";
    let lastAgeEpoch = /** @type {number | null | undefined} */ (undefined);

    /** @param {import("./activity-model.js").ActivityFeedRowDescription} desc */
    function apply(desc) {
      if (desc.external) {
        frame.element.setAttribute("target", "_blank");
        frame.element.setAttribute("rel", "noopener noreferrer");
      } else {
        frame.element.removeAttribute("target");
        frame.element.removeAttribute("rel");
      }
      if (desc.icon !== lastIcon) {
        lastIcon = desc.icon;
        iconEl.innerHTML = mb.pulseGlyph(desc.icon);
      }
      iconEl.className = `folder-activity-feed-icon folder-activity-tone-${desc.tone}`;
      titleText.textContent = desc.title;

      if (desc.pill) {
        pillEl.textContent = desc.pill;
        pillEl.hidden = false;
      } else {
        pillEl.textContent = "";
        pillEl.hidden = true;
      }

      // Preserve actor avatar `<img>` DOM node whenever `avatarUrl` is unchanged!
      if (desc.actorName) {
        if (!actorIdentityEl || mountedAvatarUrl !== desc.avatarUrl) {
          actorIdentityEl = mb.actorIdentity(desc.actorName, {
            avatar: desc.avatarUrl,
            className: "folder-activity-actor",
            loading: "eager",
          });
          mountedAvatarUrl = desc.avatarUrl;
          actorSlot.replaceChildren(actorIdentityEl);
        } else {
          const nameNode = actorIdentityEl.querySelector(".actor-name");
          if (nameNode && nameNode.textContent !== desc.actorName) {
            nameNode.textContent = desc.actorName;
          }
        }
        actorSlot.hidden = false;
      } else {
        actorIdentityEl = null;
        mountedAvatarUrl = null;
        actorSlot.replaceChildren();
        actorSlot.hidden = true;
      }

      badgeEl.textContent = desc.badge;
      badgeEl.className = `file-header-badge folder-activity-kind-badge folder-activity-badge-${desc.tone}`;

      if (desc.detailText) {
        detailEl.textContent = desc.detailText;
        detailEl.hidden = false;
      } else {
        detailEl.textContent = "";
        detailEl.hidden = true;
      }

      if (desc.updatedEpoch !== lastAgeEpoch) {
        lastAgeEpoch = desc.updatedEpoch;
        if (desc.updatedEpoch !== null) {
          ageSlot.replaceChildren(
            mb.ageLabel(desc.updatedEpoch, {
              style: "relative",
              tip: exactTimestampTip(mb, desc.updatedEpoch),
            }),
          );
        } else {
          ageSlot.replaceChildren();
        }
      }
    }

    apply(initial);
    return {
      update: apply,
      dispose() {
        actorIdentityEl = null;
        mountedAvatarUrl = null;
      },
    };
  };

  for (const type of ["event", "update"]) {
    if (!store.getView(type, "wide-row")) {
      store.registerView(type, "wide-row", {
        describe: (obj) =>
          describeFeedRow(obj, {
            formatInteger: mb.formatInteger,
            shortCommit: mb.shortCommit,
          }),
        paint: paintRow,
      });
    }
  }
}

/**
 * Render and mount the `Activity` (`Y`) root folder view into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   isGithub?: boolean,
 *   pagePath?: string,
 *   canPin?: boolean,
 *   fetch?: typeof fetch,
 *   nowMs?: number,
 *   useUtcDaySections?: boolean,
 * }} [options]
 * @returns {Promise<Readonly<{ready: Promise<void>, refresh: () => Promise<boolean>, dispose: () => void}>>}
 */
export async function renderActivityView(container, _ctx, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  const stylesReady = ensureActivityStyles(doc);
  ensureFeedObjectViews(mb);

  const isGithub =
    options.isGithub !== undefined
      ? options.isGithub === true
      : isGithubRepoRoot(
          typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : null,
        );

  const canPin =
    options.canPin !== undefined
      ? options.canPin === true
      : Boolean(
          typeof window !== "undefined" &&
            (window.METABROWSER_SOURCE_PIN ||
              window.METABROWSER_SOURCE_CHECKOUT ||
              (typeof doc.getElementById === "function" &&
                doc.getElementById("source-ref-selector"))),
        );

  /** @type {typeof fetch} */
  const fetchImpl = (input, init) => {
    const fn = options.fetch ?? (typeof fetch === "function" ? fetch : null);
    if (typeof fn !== "function") {
      return Promise.reject(new Error("fetch is unavailable"));
    }
    return fn(input, init);
  };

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
  const findCounterpartCorner = () => {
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

  /** @returns {import("./activity-model.js").ParsedActivityFragment} */
  const readCurrentFragment = () => {
    const navFrag = mb.navigation?.current?.()?.fragment;
    const parsedNav = parseActivityFragment(navFrag);
    if (parsedNav.matched) {
      return parsedNav;
    }
    const hashFrag = typeof location !== "undefined" ? location.hash : "";
    return parseActivityFragment(hashFrag);
  };

  const initialFragment = readCurrentFragment();

  // ── View state ────────────────────────────────────────────────────────
  /** @type {import("./activity-model.js").ActivityWindow} */
  let activeWindow = ACTIVITY_DEFAULT_WINDOW;
  /** @type {import("./activity-model.js").ActivityScope} */
  let activeScope = "default";
  /** @type {import("./activity-model.js").ActivityKindGroupId} */
  let activeKindGroup = "all";
  /** @type {string | null} */
  let actorFilter = initialFragment.actor;
  /** @type {import("./activity-model.js").ActivityBucketFilter | null} */
  let activeBucket = null;

  let releasesExpanded = true;
  let branchesExpanded = true;
  let scrollToReleasesPending = initialFragment.section === "releases";
  let disposed = false;
  let claimedCounterpart = false;
  let loadingMore = false;
  let pinSwitching = false;
  let pinChangedEventSeen =
    typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  /** @type {Set<string>} */
  const expandedReleaseIds = new Set();
  /**
   * Cached inert Markdown renders keyed by `${releaseId}\0${revision}`.
   * @type {Map<string, {status: "loading" | "ready" | "plain" | "error", html?: string, assets?: unknown, truncated?: boolean, linkBase?: string}>}
   */
  const releaseNotesCache = new Map();
  let currentReleaseRevisionKey = "initial";
  /** @type {Promise<void> | null} */
  let kpressAssetsPromise = null;
  /** @type {AbortController | null} */
  let refsController = null;
  /** @type {{branches: readonly unknown[], tags: readonly unknown[]}} */
  let refsSnapshot = { branches: [], tags: [] };
  let tagRefsLoaded = false;

  // ── Root DOM structure ────────────────────────────────────────────────
  const root = doc.createElement("div");
  root.className = "folder-activity";

  // Toolbar
  const filterControls = mb.filterControls;
  const toolbar = doc.createElement("div");
  toolbar.className = "folder-activity-toolbar";

  const choicesWrap = doc.createElement("div");
  choicesWrap.className = "folder-activity-toolbar-group folder-activity-choice-groups";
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
      choicesWrap.innerHTML =
        filterControls.groupHtml({
          key: "activity-window",
          select: "one",
          layout: "joined",
          label: "Time window",
          options: ACTIVITY_WINDOWS.map((w) => ({ value: w.id, label: w.label })),
          value: activeWindow,
        }) +
        filterControls.groupHtml({
          key: "activity-scope",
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

  const activeFiltersWrap = doc.createElement("div");
  activeFiltersWrap.className = "folder-activity-toolbar-group folder-activity-active-filters";
  activeFiltersWrap.hidden = true;

  const freshnessEl = doc.createElement("span");
  freshnessEl.className = "folder-activity-freshness";
  freshnessEl.hidden = true;

  const toolbarEnd = doc.createElement("div");
  toolbarEnd.className = "folder-activity-toolbar-end";
  toolbarEnd.append(activeFiltersWrap, freshnessEl);

  toolbar.append(choicesWrap, toolbarEnd);

  const unbindToolbarControls = filterControls
    ? filterControls.bind(toolbar, {
        onChange(key, value, select) {
          if (select !== "one") {
            return;
          }
          if (key === "activity-window" && isActivityWindow(value)) {
            if (activeWindow === value) {
              return;
            }
            activeWindow = value;
            activeBucket = null;
            acquirePulse();
            if (ghActivityHandle) {
              acquireGhActivity();
            } else {
              syncBranchesForGhActivity();
            }
            acquireUpdates();
            repaint();
          } else if (key === "activity-scope" && (value === "default" || value === "all")) {
            if (activeScope === value) {
              return;
            }
            activeScope = value;
            activeBucket = null;
            acquirePulse();
            acquireUpdates();
            repaint();
          }
        },
      })
    : () => {};

  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "folder-activity-notice-slot";
  noticeSlot.hidden = true;

  const pinStatusSlot = doc.createElement("div");
  pinStatusSlot.className = "folder-activity-pin-status";
  pinStatusSlot.setAttribute("role", "status");
  pinStatusSlot.hidden = true;

  const stateSlot = doc.createElement("div");
  stateSlot.className = "folder-activity-state-slot";
  stateSlot.hidden = true;

  const contentEl = doc.createElement("div");
  contentEl.className = "folder-activity-content";
  contentEl.hidden = true;

  // Band 1: Pulse Summary
  const summaryBand = doc.createElement("section");
  summaryBand.className = "folder-activity-band folder-activity-summary";
  summaryBand.setAttribute("aria-label", "Repository pulse summary");
  const kpiGrid = doc.createElement("div");
  kpiGrid.className = "folder-activity-kpi-grid";
  const velocityWrap = doc.createElement("div");
  velocityWrap.className = "folder-activity-velocity-bars";
  velocityWrap.hidden = true;
  const chartsGrid = doc.createElement("div");
  chartsGrid.className = "folder-activity-charts-grid";
  summaryBand.append(kpiGrid, velocityWrap, chartsGrid);

  // Band 2: Collapsible Releases & Active Branches
  const instanceId = `folder-activity-${++activityInstanceSequence}`;
  const highlightsBand = doc.createElement("div");
  highlightsBand.className = "folder-activity-band folder-activity-highlights";

  const releasesSection = doc.createElement("section");
  releasesSection.className = "folder-activity-section folder-activity-releases";
  releasesSection.setAttribute("data-section", "activity-releases");
  const releasesToggleId = `${instanceId}-releases-toggle`;
  const releasesBodyId = `${instanceId}-releases-body`;
  releasesSection.setAttribute("aria-labelledby", releasesToggleId);
  const releasesHeading = doc.createElement("h2");
  releasesHeading.className = "section-heading folder-activity-section-heading";
  const releasesToggle = doc.createElement("button");
  releasesToggle.type = "button";
  releasesToggle.id = releasesToggleId;
  releasesToggle.className =
    "section-disclosure-trigger disclosure-toggle folder-activity-section-toggle";
  releasesToggle.setAttribute("aria-expanded", "true");
  releasesToggle.setAttribute("aria-controls", releasesBodyId);
  releasesToggle.addEventListener("click", () => {
    releasesExpanded = !releasesExpanded;
    repaint();
  });
  releasesHeading.append(releasesToggle);
  const releasesBody = doc.createElement("div");
  releasesBody.id = releasesBodyId;
  releasesBody.className = "folder-activity-section-body";
  const releasesList = doc.createElement("ul");
  releasesList.className = "folder-activity-releases-list";
  releasesBody.append(releasesList);
  releasesSection.append(releasesHeading, releasesBody);

  const branchesSection = doc.createElement("section");
  branchesSection.className = "folder-activity-section folder-activity-branches";
  branchesSection.setAttribute("data-section", "activity-branches");
  const branchesToggleId = `${instanceId}-branches-toggle`;
  const branchesBodyId = `${instanceId}-branches-body`;
  branchesSection.setAttribute("aria-labelledby", branchesToggleId);
  const branchesHeading = doc.createElement("h2");
  branchesHeading.className = "section-heading folder-activity-section-heading";
  const branchesToggle = doc.createElement("button");
  branchesToggle.type = "button";
  branchesToggle.id = branchesToggleId;
  branchesToggle.className =
    "section-disclosure-trigger disclosure-toggle folder-activity-section-toggle";
  branchesToggle.setAttribute("aria-expanded", "true");
  branchesToggle.setAttribute("aria-controls", branchesBodyId);
  branchesToggle.addEventListener("click", () => {
    branchesExpanded = !branchesExpanded;
    repaint();
  });
  branchesHeading.append(branchesToggle);
  const branchesBody = doc.createElement("div");
  branchesBody.id = branchesBodyId;
  branchesBody.className = "folder-activity-section-body";
  const branchesList = doc.createElement("ul");
  branchesList.className = "folder-activity-branches-list";
  branchesBody.append(branchesList);
  branchesSection.append(branchesHeading, branchesBody);

  highlightsBand.append(releasesSection, branchesSection);

  // Band 3: Full News Feed
  const feedBand = doc.createElement("section");
  feedBand.className = "folder-activity-band folder-activity-feed";
  feedBand.setAttribute("aria-label", "Activity feed");

  const feedHead = doc.createElement("div");
  feedHead.className = "folder-activity-feed-head";
  const feedHeading = doc.createElement("h2");
  feedHeading.className = "section-heading folder-activity-feed-heading";
  const coverageBar = doc.createElement("div");
  coverageBar.className = "folder-activity-coverage";
  coverageBar.hidden = true;
  feedHead.append(feedHeading, coverageBar);

  const kindChipsBar = doc.createElement("div");
  kindChipsBar.className = "folder-activity-kind-chips";
  const unbindKindControls = filterControls
    ? filterControls.bind(kindChipsBar, {
        onChange(key, value, select) {
          if (select !== "one" || key !== "activity-kind" || typeof value !== "string") {
            return;
          }
          const nextKind = findActivityKindGroup(value).id;
          if (activeKindGroup === nextKind) {
            return;
          }
          activeKindGroup = nextKind;
          acquireUpdates();
          repaint();
        },
      })
    : () => {};

  const feedListHost = doc.createElement("div");
  feedListHost.className = "folder-activity-feed-list-host";

  const paginationRow = doc.createElement("div");
  paginationRow.className = "folder-activity-pagination";
  paginationRow.hidden = true;
  const paginationText = doc.createElement("span");
  paginationText.className = "folder-activity-pagination-count";
  const loadMoreBtn = doc.createElement("button");
  loadMoreBtn.type = "button";
  loadMoreBtn.className = "btn folder-activity-load-more";
  loadMoreBtn.textContent = "Load more";
  loadMoreBtn.addEventListener("click", () => {
    void loadNextFeedPage();
  });
  paginationRow.append(paginationText, loadMoreBtn);

  feedBand.append(feedHead, kindChipsBar, feedListHost, paginationRow);

  contentEl.append(summaryBand, highlightsBand, feedBand);
  root.append(toolbar, noticeSlot, pinStatusSlot, stateSlot, contentEl);
  container.replaceChildren(root);

  // ── Shared projection handles ─────────────────────────────────────────
  /** @type {MetabrowserProjectionHandle | null} */
  let pulseHandle = null;
  /** @type {() => void} */
  let unsubPulse = () => {};
  let pulseKey = "";

  /** @type {MetabrowserProjectionHandle | null} */
  let updatesHandle = null;
  /** @type {() => void} */
  let unsubUpdates = () => {};
  let updatesKey = "";

  /** @type {MetabrowserProjectionHandle | null} */
  let ghActivityHandle = null;
  /** @type {() => void} */
  let unsubGhActivity = () => {};
  let ghActivityKey = "";
  /** @type {readonly string[]} */
  let trackedBranches = Object.freeze([]);
  let trackedBranchesSig = "";
  /** @type {string | null} */
  let lastSeenGhRevision = null;
  /** @type {string | null} */
  let lastRefreshedUpdatesForGhRev = null;
  let sawGhRefreshing = false;
  let inManualRefresh = false;

  /** @type {MetabrowserProjectionHandle | null} */
  const metaHandle = isGithub ? mb.objects.projection({ name: "repo-metadata" }) : null;
  const unsubMeta = metaHandle ? metaHandle.subscribe(() => repaint()) : () => {};

  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  // ── Preserved DOM caches (avatar `<img>` survival across repaints) ────
  /**
   * @type {Map<string, {
   *   li: HTMLLIElement,
   *   avatarUrl: string | null,
   *   actorWrap: HTMLSpanElement,
   *   metaSig: string,
   *   notesSig: string,
   *   notesBtn: HTMLButtonElement | null,
   *   notesHost: HTMLDivElement,
   * }>}
   */
  const releaseDomCache = new Map();

  let lastNoticeSig = "";
  let lastFreshnessSig = "";
  let lastActiveFiltersSig = "";
  let lastSummarySig = "";
  let lastBranchesSig = "";
  let lastKindChipsSig = "";
  let lastCoverageSig = "";
  let lastFeedRowsRef = /** @type {readonly MetabrowserObjectRecord[] | null} */ (null);
  let lastFeedEmptyText = "";
  let lastFeedError = /** @type {Readonly<{message: string, retryable: boolean}> | null} */ (null);

  // ── Reactive collection adapter for `mb.objects.mountList` ────────────
  /** @type {Set<() => void>} */
  const feedCollectionListeners = new Set();
  /** @type {readonly MetabrowserObjectRecord[]} */
  let currentFeedRows = Object.freeze([]);
  /** @type {MetabrowserFreshness} */
  let currentFeedFreshness = "pending";

  /** @type {MetabrowserCollectionHandle} */
  const feedCollection = Object.freeze({
    ref: Object.freeze({ name: "activity-updates" }),
    rows: () => currentFeedRows,
    freshness: () => currentFeedFreshness,
    error: () => updatesHandle?.error() ?? null,
    refresh: () =>
      updatesHandle ? updatesHandle.refresh().then(() => undefined) : Promise.resolve(undefined),
    more: () =>
      updatesHandle
        ? updatesHandle.refresh({ more: true }).then(() => undefined)
        : Promise.resolve(undefined),
    /** @param {() => void} listener */
    subscribe(listener) {
      feedCollectionListeners.add(listener);
      return () => {
        feedCollectionListeners.delete(listener);
      };
    },
    release() {},
  });

  function notifyFeedCollection() {
    for (const listener of [...feedCollectionListeners]) {
      listener();
    }
  }

  /** @type {MetabrowserObjectListHandle | null} */
  let feedListHandle = null;

  const scrollRoot =
    (typeof container.closest === "function" ? container.closest("#preview-pane") : null) ??
    (typeof doc.getElementById === "function" ? doc.getElementById("preview-pane") : null);

  /**
   * Lazily fetch `/api/updates/item` when a clumped `UpdateRow` is expanded inside Band 3.
   *
   * @param {HTMLElement} host
   * @param {MetabrowserObjectRecord} object
   * @returns {() => void}
   */
  function renderClumpedChildren(host, object) {
    const controller = new AbortController();
    const loading = mb.createLoadingProgress("missing", "Loading activity details");
    host.replaceChildren(loading);

    const params = new URLSearchParams({
      type: "update",
      id: object.id,
      window: activeWindow,
      scope: activeScope,
    });
    if (activeBucket) {
      params.set("bucket_start", activeBucket.start);
      params.set("bucket_end", activeBucket.end);
    }
    const route = `/api/updates/item?${params.toString()}`;

    void fetchImpl(route, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then((payload) => {
        if (controller.signal.aborted || disposed) {
          return;
        }
        const rec =
          payload && typeof payload === "object"
            ? /** @type {Record<string, unknown>} */ (payload)
            : null;
        const summaries = Array.isArray(rec?.member_summaries) ? rec.member_summaries : [];
        if (summaries.length === 0) {
          const empty = doc.createElement("p");
          empty.className = "folder-activity-child-empty";
          empty.textContent = "No member details available.";
          host.replaceChildren(empty);
          return;
        }
        const list = doc.createElement("ul");
        list.className = "folder-activity-children-list";
        for (const raw of summaries) {
          if (!raw || typeof raw !== "object") {
            continue;
          }
          const item = /** @type {Record<string, unknown>} */ (raw);
          const li = doc.createElement("li");
          li.className = "folder-activity-child-item";
          const rawHref = typeof item.href === "string" ? item.href : "";
          const relHref = safeRelativeHref(rawHref);
          const extHref = relHref ? null : safeHttpUrl(rawHref);
          const href = relHref ?? extHref;
          const rowEl = doc.createElement(href ? "a" : "span");
          rowEl.className = "folder-activity-child-row";
          if (href) {
            rowEl.setAttribute("href", href);
            if (extHref) {
              rowEl.setAttribute("target", "_blank");
              rowEl.setAttribute("rel", "noopener noreferrer");
            } else {
              rowEl.addEventListener("click", (event) => {
                const mouse = /** @type {MouseEvent} */ (event);
                if (!isPlainPrimaryClick(mouse)) {
                  return;
                }
                if (
                  typeof mb.navigation?.openRoute === "function" &&
                  mb.navigation.openRoute(href)
                ) {
                  mouse.preventDefault();
                }
              });
            }
          }
          if (item.type === "commit" && typeof item.id === "string" && item.id) {
            const sha = doc.createElement("code");
            sha.className = "git-commit-sha";
            sha.textContent = mb.shortCommit(item.id);
            rowEl.append(sha);
          }
          const titleSpan = doc.createElement("span");
          titleSpan.className = "folder-activity-child-title";
          titleSpan.textContent =
            typeof item.title === "string" && item.title.trim()
              ? item.title.trim()
              : String(item.id ?? "Item");
          rowEl.append(titleSpan);
          const actorObj =
            item.actor && typeof item.actor === "object"
              ? /** @type {Record<string, unknown>} */ (item.actor)
              : null;
          const actorLabel =
            typeof actorObj?.name === "string" && actorObj.name.trim()
              ? actorObj.name.trim()
              : typeof actorObj?.login === "string" && actorObj.login.trim()
                ? actorObj.login.trim()
                : null;
          if (actorLabel) {
            const who = doc.createElement("span");
            who.className = "folder-activity-child-actor";
            who.textContent = actorLabel;
            rowEl.append(who);
          }
          const ep = parseUtcEpochSeconds(item.updated_at);
          if (ep !== null) {
            rowEl.append(
              mb.ageLabel(ep, {
                style: "relative",
                className: "folder-activity-child-age",
                tip: exactTimestampTip(mb, ep),
              }),
            );
          }
          li.append(rowEl);
          list.append(li);
        }
        /** @type {Node[]} */
        const nodes = [list];
        const rowObj = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
        if (rowObj.members_truncated === true) {
          const note = doc.createElement("p");
          note.className = "folder-activity-child-note";
          note.textContent = "Additional items in this group are omitted.";
          nodes.push(note);
        }
        host.replaceChildren(...nodes);
      })
      .catch(() => {
        if (controller.signal.aborted || disposed) {
          return;
        }
        const errEl = doc.createElement("p");
        errEl.className = "folder-activity-child-empty";
        errEl.textContent = "Could not load group details.";
        host.replaceChildren(errEl);
      });

    return () => {
      controller.abort();
    };
  }

  /** @param {MetabrowserObjectRecord} object */
  function activateFeedRow(object) {
    const rawHref = typeof object.href === "string" ? object.href : "";
    const relHref = safeRelativeHref(rawHref);
    if (relHref) {
      if (relHref === "/view/" && object.type === "event") {
        const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
        if (rec.kind === "release") {
          releasesExpanded = true;
          repaint();
          if (typeof releasesSection.scrollIntoView === "function") {
            releasesSection.scrollIntoView({ block: "start" });
          }
          return;
        }
      }
      if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(relHref)) {
        return;
      }
      if (typeof location !== "undefined" && typeof location.assign === "function") {
        location.assign(relHref);
      }
      return;
    }
    const extHref = safeHttpUrl(rawHref);
    if (extHref && typeof window !== "undefined" && typeof window.open === "function") {
      window.open(extHref, "_blank", "noopener,noreferrer");
    }
  }

  const mountListPromise =
    typeof mb.objects?.mountList === "function"
      ? mb.objects
          .mountList(feedListHost, {
            collection: feedCollection,
            store: mb.objects,
            shape: "wide-row",
            windowed: false,
            scrollRoot: /** @type {HTMLElement | null} */ (scrollRoot),
            activation: "enter",
            ariaLabel: "Repository activity feed",
            sectionOf: (obj) =>
              formatLocalDaySection(obj, {
                nowMs: options.nowMs,
                useUtc: options.useUtcDaySections,
              }),
            canExpand: (obj) => {
              const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (obj));
              return rec.type === "update" && Array.isArray(rec.members) && rec.members.length > 0;
            },
            renderChildren: renderClumpedChildren,
            onActivate: (obj) => {
              activateFeedRow(obj);
            },
            renderEmpty: (el) => {
              if (lastFeedError) {
                const box = doc.createElement("div");
                box.className = "notice folder-activity-notice";
                box.setAttribute("data-severity", "error");
                box.setAttribute("role", "alert");
                const msg = doc.createElement("span");
                msg.textContent = lastFeedError.message;
                box.append(msg);
                if (lastFeedError.retryable && updatesHandle) {
                  const retryBtn = doc.createElement("button");
                  retryBtn.type = "button";
                  retryBtn.className = "btn";
                  retryBtn.textContent = "Retry";
                  retryBtn.addEventListener("click", () => {
                    void updatesHandle?.refresh().catch(() => {});
                  });
                  box.append(retryBtn);
                }
                el.replaceChildren(box);
                return;
              }
              const empty = doc.createElement("p");
              empty.className = "folder-activity-empty";
              empty.textContent = lastFeedEmptyText || "No activity in this time window.";
              el.replaceChildren(empty);
            },
          })
          .then((handle) => {
            if (disposed) {
              handle.dispose();
              return;
            }
            feedListHandle = handle;
            feedListHandle.sync();
          })
          .catch(() => {})
      : Promise.resolve();

  // ── Projection acquisition helpers ────────────────────────────────────
  function acquirePulse() {
    const params = {
      window: activeWindow,
      scope: activeScope,
      include_churn: ACTIVITY_CHURN_WINDOWS.has(activeWindow) ? "1" : "0",
      sync: "0",
    };
    const nextKey = JSON.stringify(params);
    if (pulseHandle && nextKey === pulseKey) {
      return;
    }
    unsubPulse();
    pulseHandle?.release();
    pulseKey = nextKey;
    pulseHandle = mb.objects.projection({ name: "git-pulse", params });
    unsubPulse = pulseHandle.subscribe(() => {
      syncBranchesForGhActivity();
      repaint();
    });
  }

  function acquireUpdates() {
    /** @type {Record<string, string>} */
    const params = {
      window: activeWindow,
      scope: activeScope,
    };
    const group = findActivityKindGroup(activeKindGroup);
    if (group.kinds.length > 0) {
      params.kinds = group.kinds.join(",");
    }
    if (actorFilter) {
      params.actor = actorFilter;
    }
    if (activeBucket) {
      params.bucket_start = activeBucket.start;
      params.bucket_end = activeBucket.end;
    }
    if (ACTIVITY_FEED_PAGE_LIMIT !== 50) {
      params.limit = String(ACTIVITY_FEED_PAGE_LIMIT);
    }
    const nextKey = JSON.stringify(params);
    if (updatesHandle && nextKey === updatesKey) {
      return;
    }
    loadingMore = false;
    loadMoreBtn.disabled = false;
    unsubUpdates();
    updatesHandle?.release();
    updatesKey = nextKey;
    updatesHandle = mb.objects.projection({ name: "updates", params });
    unsubUpdates = updatesHandle.subscribe(() => {
      handleGhActivitySettlement();
      repaint();
    });
  }

  function acquireGhActivity() {
    if (!isGithub) {
      return;
    }
    /** @type {Record<string, string | readonly string[]>} */
    const params = { window: activeWindow };
    if (trackedBranches.length > 0) {
      params.branch = trackedBranches;
    }
    const nextKey = JSON.stringify(params);
    if (ghActivityHandle && nextKey === ghActivityKey) {
      return;
    }
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityKey = nextKey;
    ghActivityHandle = mb.objects.projection({ name: "github-activity", params });
    unsubGhActivity = ghActivityHandle.subscribe(() => {
      handleGhActivitySettlement();
      repaint();
    });
  }

  function syncBranchesForGhActivity() {
    if (!isGithub || disposed) {
      return;
    }
    const pulseSnap = pulseHandle?.get() ?? null;
    const pulseFresh = pulseHandle?.freshness() ?? "absent";
    if (!pulseSnap) {
      // Wait for initial `git-pulse` settlement so cold mount does not fire a redundant
      // branchless `github-activity` fetch before `active_branches` resolves; fall back to
      // branchless if `git-pulse` fails.
      if (pulseFresh === "error" || pulseHandle?.error()) {
        acquireGhActivity();
      }
      return;
    }
    const pulseRec =
      typeof pulseSnap === "object" ? /** @type {Record<string, unknown>} */ (pulseSnap) : null;
    if (pulseRec?.is_repo === false) {
      return;
    }
    const progress =
      pulseRec?.progress && typeof pulseRec.progress === "object"
        ? /** @type {Record<string, unknown>} */ (pulseRec.progress)
        : null;
    const progressState = typeof progress?.state === "string" ? progress.state : "";
    const nextBranches = extractActiveBranchNames(pulseRec);
    if (progressState === "indexing" && nextBranches.length === 0) {
      return;
    }
    const nextSig = JSON.stringify(nextBranches);
    if (nextSig !== trackedBranchesSig || !ghActivityHandle) {
      trackedBranches = nextBranches;
      trackedBranchesSig = nextSig;
      acquireGhActivity();
    }
  }

  /**
   * Automatically refresh `"updates"` once whenever `"github-activity"` settles with a newer
   * content-derived `revision` so freshly fetched GitHub events appear in Band 3 immediately.
   */
  function handleGhActivitySettlement() {
    if (!isGithub || disposed || !ghActivityHandle) {
      return;
    }
    const snap = ghActivityHandle.get();
    if (!snap || typeof snap !== "object") {
      return;
    }
    const rec = /** @type {Record<string, unknown>} */ (snap);
    if (rec.refreshing === true) {
      sawGhRefreshing = true;
      return;
    }
    const rev = typeof rec.revision === "string" && rec.revision ? rec.revision : null;
    if (!rev) {
      sawGhRefreshing = false;
      return;
    }
    const prevRev = lastSeenGhRevision;
    lastSeenGhRevision = rev;
    if (inManualRefresh) {
      sawGhRefreshing = false;
      return;
    }
    const updatesSnap = updatesHandle?.get();
    const updatesHasPendingGh = Boolean(
      updatesSnap &&
        typeof updatesSnap === "object" &&
        Array.isArray(/** @type {Record<string, unknown>} */ (updatesSnap).sources) &&
        /** @type {Array<Record<string, unknown>>} */ (
          /** @type {Record<string, unknown>} */ (updatesSnap).sources
        ).some((s) => s && s.id === "github-activity" && s.state !== "ready"),
    );
    const shouldRefreshUpdates =
      rev !== lastRefreshedUpdatesForGhRev &&
      (updatesHasPendingGh ||
        (prevRev !== null && rev !== prevRev) ||
        (sawGhRefreshing && (prevRev === null || rev !== prevRev)));
    sawGhRefreshing = false;
    if (shouldRefreshUpdates && updatesHandle && !pinChangedEventSeen) {
      lastRefreshedUpdatesForGhRev = rev;
      void updatesHandle.refresh().catch(() => {});
    }
  }

  /**
   * Fetch `/api/source/refs?kind=tag` only for offline/local-Git tag fallback (never loads
   * `/api/source/refs?kind=branch`; GitHub branch PR chips come from `github-activity?branch=`).
   */
  async function loadTagRefs() {
    if (disposed || pinChangedEventSeen) {
      return;
    }
    tagRefsLoaded = true;
    refsController?.abort();
    const controller = new AbortController();
    refsController = controller;
    try {
      const res = await fetchImpl("/api/source/refs?kind=tag", {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      });
      if (!res.ok || controller.signal.aborted || disposed) {
        return;
      }
      const body = await res.json();
      if (controller.signal.aborted || disposed) {
        return;
      }
      const tags = body && typeof body === "object" && Array.isArray(body.refs) ? body.refs : [];
      refsSnapshot = { branches: refsSnapshot.branches, tags };
      repaint();
    } catch {
      // Optional fallback; ignore transient errors.
    }
  }

  /**
   * Pin the server to a branch or tag via `POST /api/source/pin` under `MetabrowserSourcePinGuard`.
   *
   * @param {string} refName
   */
  async function pinToRef(refName) {
    if (!refName || pinSwitching || disposed) {
      return;
    }
    pinSwitching = true;
    pinStatusSlot.textContent = `Opening ${refName.replace(/^refs\/(?:heads|tags)\//, "")}…`;
    pinStatusSlot.hidden = false;
    /** @type {(leaving: boolean) => void} */
    let decided = () => {};
    let leaving = false;
    const held =
      typeof window !== "undefined"
        ? window.MetabrowserSourcePinGuard?.hold(
            new Promise((resolve) => {
              decided = resolve;
            }),
          )
        : undefined;
    if (held === false) {
      decided(false);
      pinSwitching = false;
      pinStatusSlot.textContent = "Another switch is already in progress.";
      return;
    }
    try {
      const response = await fetchImpl("/api/source/pin", {
        method: "POST",
        headers: { "content-type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ ref: refName }),
      });
      if (response.status === 200) {
        leaving = true;
        if (typeof location !== "undefined" && typeof location.assign === "function") {
          location.assign("/view/");
        }
      } else {
        pinStatusSlot.textContent =
          response.status === 202
            ? "This branch or tag is still being fetched. Try again shortly."
            : "Could not open this branch or tag.";
      }
    } catch {
      pinStatusSlot.textContent = "Could not open this branch or tag.";
    } finally {
      decided(leaving);
      if (!leaving) {
        pinSwitching = false;
      }
    }
  }

  /**
   * Lazily fetch and sanitize inert KPress release notes via `/api/plugin/github/release-markdown`.
   *
   * @param {import("./activity-model.js").ActivityReleaseItem} rel
   * @param {string} revisionKey
   * @param {{repaintOnStart?: boolean}} [opts]
   */
  async function loadReleaseNotes(rel, revisionKey, opts = {}) {
    const cacheKey = `${rel.id}\0${revisionKey}`;
    const existing = releaseNotesCache.get(cacheKey);
    if (existing && (existing.status === "loading" || existing.status === "ready")) {
      return;
    }
    releaseNotesCache.set(cacheKey, { status: "loading" });
    if (opts.repaintOnStart !== false) {
      repaint();
    }
    try {
      const res = await fetchImpl(
        `/api/plugin/github/release-markdown?id=${encodeURIComponent(rel.id)}`,
        {
          method: "GET",
          headers: { Accept: "application/json" },
          cache: "no-store",
        },
      );
      if (disposed || revisionKey !== currentReleaseRevisionKey) {
        return;
      }
      if (!res.ok) {
        releaseNotesCache.set(cacheKey, { status: rel.notesExcerpt ? "plain" : "error" });
        repaint();
        return;
      }
      const body = await res.json();
      if (disposed || revisionKey !== currentReleaseRevisionKey) {
        return;
      }
      const html = typeof body?.html === "string" ? body.html : "";
      const truncated = body?.truncated === true;
      const assets = body?.assets;
      if (html) {
        try {
          if (typeof mb.ensureAsset === "function") {
            await mb.ensureAsset("inert-html");
          }
          if (assets && typeof mb.loadKpressAssets === "function") {
            kpressAssetsPromise ??= mb.loadKpressAssets(assets).catch(() => {
              kpressAssetsPromise = null;
            });
            await kpressAssetsPromise;
          }
        } catch {
          // Fall back to plain text below when inert-html cannot load.
        }
      }
      if (disposed || revisionKey !== currentReleaseRevisionKey) {
        return;
      }
      const hasInert = Boolean(
        typeof window !== "undefined" &&
          window.MetabrowserInertHtml &&
          typeof window.MetabrowserInertHtml.sanitizeHtml === "function" &&
          typeof window.MetabrowserInertHtml.kpressProse === "function",
      );
      if (html && hasInert) {
        releaseNotesCache.set(cacheKey, {
          status: "ready",
          html,
          assets,
          truncated,
          linkBase: rel.externalUrl ?? "about:blank",
        });
      } else {
        releaseNotesCache.set(cacheKey, {
          status: rel.notesExcerpt ? "plain" : "error",
          truncated,
        });
      }
    } catch {
      if (disposed || revisionKey !== currentReleaseRevisionKey) {
        return;
      }
      releaseNotesCache.set(cacheKey, { status: rel.notesExcerpt ? "plain" : "error" });
    }
    if (!disposed) {
      repaint();
    }
  }

  async function loadNextFeedPage() {
    if (disposed || loadingMore || !updatesHandle) {
      return;
    }
    const snap = updatesHandle.get();
    const rec =
      snap && typeof snap === "object" ? /** @type {Record<string, unknown>} */ (snap) : null;
    const nextAfter =
      typeof rec?.next_after === "string" && rec.next_after.length > 0 ? rec.next_after : null;
    if (!nextAfter) {
      return;
    }
    loadingMore = true;
    loadMoreBtn.disabled = true;
    try {
      await updatesHandle.refresh({ after: nextAfter });
    } catch {
      // Stale cursors restart cleanly from page 1 inside the projection.
    } finally {
      loadingMore = false;
      if (!disposed) {
        loadMoreBtn.disabled = false;
        repaint();
      }
    }
  }

  /** @param {string | null} nextActor */
  function setActorFilter(nextActor) {
    if (actorFilter === nextActor) {
      return;
    }
    actorFilter = nextActor;
    if (typeof mb.navigation?.open === "function") {
      void mb.navigation
        .open(
          { path: "", fragment: formatActivityFragment({ actor: actorFilter }) },
          { replace: true, viewId: "activity" },
        )
        .catch(() => {});
    }
    acquireUpdates();
    repaint();
  }

  // ── Painters ──────────────────────────────────────────────────────────
  /** @param {import("./activity-model.js").ActivityViewDescription["githubNotice"]} notice */
  function paintGitHubNotice(notice) {
    const sig = JSON.stringify(notice);
    if (sig === lastNoticeSig) {
      return;
    }
    lastNoticeSig = sig;
    if (!notice.show || !notice.message) {
      noticeSlot.hidden = true;
      noticeSlot.replaceChildren();
      return;
    }
    const box = doc.createElement("div");
    box.className = "notice folder-activity-notice";
    if (notice.severity === "error") {
      box.setAttribute("data-severity", "error");
      box.setAttribute("role", "alert");
    } else {
      box.setAttribute("data-severity", "warning");
      box.setAttribute("role", "status");
    }
    const msg = doc.createElement("span");
    msg.textContent = notice.message;
    box.append(msg);
    if (notice.actionLabel && ghActivityHandle) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "btn";
      btn.textContent = notice.actionLabel;
      btn.addEventListener("click", () => {
        void ghActivityHandle?.refresh({ retry: true }).catch(() => {});
      });
      box.append(btn);
    }
    noticeSlot.replaceChildren(box);
    noticeSlot.hidden = false;
  }

  /** @param {import("./activity-model.js").ActivityViewDescription["freshness"]} freshness */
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
      className: "folder-activity-freshness-age",
      tip: exactTimestampTip(mb, freshness.updatedEpoch),
    });
    freshnessEl.replaceChildren(doc.createTextNode("Updated "), age);
    freshnessEl.hidden = false;
  }

  /** @param {import("./activity-model.js").ActivityViewDescription} desc */
  function paintActiveFilterChips(desc) {
    const sig = JSON.stringify([desc.actorFilter, desc.actorLabel, desc.activeBucket]);
    if (sig === lastActiveFiltersSig) {
      return;
    }
    lastActiveFiltersSig = sig;
    /** @type {Node[]} */
    const chips = [];
    if (desc.actorFilter && desc.actorLabel) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "chip folder-activity-filter-chip folder-activity-actor-chip";
      btn.setAttribute("data-active", "true");
      btn.setAttribute("aria-label", `Clear contributor filter ${desc.actorLabel}`);
      btn.textContent = `Contributor: ${desc.actorLabel} ×`;
      btn.addEventListener("click", () => {
        setActorFilter(null);
      });
      chips.push(btn);
    }
    if (desc.activeBucket) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "chip folder-activity-filter-chip folder-activity-bucket-chip";
      btn.setAttribute("data-active", "true");
      btn.setAttribute("aria-label", `Clear time bucket ${desc.activeBucket.label}`);
      btn.textContent = `${desc.activeBucket.label} ×`;
      btn.addEventListener("click", () => {
        activeBucket = null;
        acquireUpdates();
        repaint();
      });
      chips.push(btn);
    }
    activeFiltersWrap.replaceChildren(...chips);
    activeFiltersWrap.hidden = chips.length === 0;
  }

  /** @param {import("./activity-model.js").ActivityViewDescription} desc */
  function paintBand1Summary(desc) {
    const sig = JSON.stringify({
      summary: desc.summary,
      shallow: desc.shallow,
      shallowSince: desc.shallowSince,
      truncated: desc.truncated,
    });
    if (sig === lastSummarySig) {
      return;
    }
    lastSummarySig = sig;

    const { summary } = desc;
    /** @type {HTMLElement[]} */
    const cards = [];

    /**
     * Build one KPI card (optionally interactive link/button).
     *
     * @param {{
     *   key: string,
     *   label: string,
     *   primaryNodes: readonly (Node | string)[],
     *   secondaryNodes?: readonly (Node | string)[],
     *   href?: string | null,
     *   external?: boolean,
     *   onClick?: (() => void) | null,
     *   tip?: string | null,
     * }} cfg
     */
    const addKpi = (cfg) => {
      const el = doc.createElement(cfg.href ? "a" : cfg.onClick ? "button" : "div");
      el.className = `folder-activity-kpi folder-activity-kpi-${cfg.key}`;
      if (cfg.href) {
        el.setAttribute("href", cfg.href);
        if (cfg.external) {
          el.setAttribute("target", "_blank");
          el.setAttribute("rel", "noopener noreferrer");
        } else if (cfg.onClick) {
          el.addEventListener("click", (event) => {
            const mouse = /** @type {MouseEvent} */ (event);
            if (!isPlainPrimaryClick(mouse)) {
              return;
            }
            mouse.preventDefault();
            cfg.onClick?.();
          });
        }
      } else if (cfg.onClick) {
        el.setAttribute("type", "button");
        el.addEventListener("click", cfg.onClick);
      }
      if (cfg.tip) {
        el.setAttribute("data-tip-text", cfg.tip);
      }
      const lbl = doc.createElement("span");
      lbl.className = "folder-activity-kpi-label";
      lbl.textContent = cfg.label;
      const val = doc.createElement("span");
      val.className = "folder-activity-kpi-value";
      val.append(...cfg.primaryNodes);
      el.append(lbl, val);
      if (cfg.secondaryNodes && cfg.secondaryNodes.length > 0) {
        const sub = doc.createElement("span");
        sub.className = "folder-activity-kpi-sub";
        sub.append(...cfg.secondaryNodes);
        el.append(sub);
      }
      cards.push(el);
    };

    // 1. Commits KPI
    const commitsSub =
      summary.commits.nonMerge !== summary.commits.total
        ? mb.countPartsNodes([{ number: mb.formatInteger(summary.commits.nonMerge) }, " non-merge"])
        : [];
    addKpi({
      key: "commits",
      label: "Commits",
      primaryNodes: mb.countPartsNodes([
        { number: mb.formatInteger(summary.commits.total) },
        summary.commits.total === 1 ? " commit" : " commits",
      ]),
      secondaryNodes: commitsSub,
      href: summary.commits.latestCommitHref,
      onClick: () => openMainSurface(mb, "git", summary.commits.latestCommitHref, doc),
    });

    // 2. Contributors KPI
    addKpi({
      key: "contributors",
      label: "Contributors",
      primaryNodes: mb.countPartsNodes([
        { number: mb.formatInteger(summary.contributors.active) },
        " active",
      ]),
      secondaryNodes:
        summary.contributors.total > 0
          ? mb.countPartsNodes([
              "of ",
              { number: mb.formatInteger(summary.contributors.total) },
              " total",
            ])
          : [],
      href: summary.contributors.href,
      onClick: () => {
        if (typeof mb.navigation?.open === "function") {
          void mb.navigation.open({ path: "" }, { viewId: "contributors" });
        }
      },
    });

    // 3. Pull Requests KPI (GitHub)
    if (summary.pulls.show) {
      /** @type {Array<MetabrowserCountParts[number]>} */
      const prPrimary = summary.pulls.available
        ? [
            { number: mb.formatInteger(summary.pulls.merged) },
            " merged ",
            { separator: "·", spoken: ", " },
            " ",
            { number: mb.formatInteger(summary.pulls.opened) },
            " opened",
            ...(summary.pulls.closed > 0
              ? [
                  " ",
                  { separator: "·", spoken: ", " },
                  " ",
                  { number: mb.formatInteger(summary.pulls.closed) },
                  " closed",
                ]
              : []),
          ]
        : [{ number: mb.formatInteger(summary.pulls.openTotal ?? 0) }, " open"];
      /** @type {Array<MetabrowserCountParts[number]>} */
      const prSub = [];
      if (summary.pulls.openTotal !== null && summary.pulls.available) {
        prSub.push({ number: mb.formatInteger(summary.pulls.openTotal) }, " open");
        if (summary.pulls.openReady > 0) {
          prSub.push(
            " ",
            { separator: "·", spoken: ", " },
            " ",
            { number: mb.formatInteger(summary.pulls.openReady) },
            " ready",
          );
        }
        if (summary.pulls.openFailing > 0) {
          prSub.push(
            " ",
            { separator: "·", spoken: ", " },
            " ",
            { number: mb.formatInteger(summary.pulls.openFailing) },
            " failing",
          );
        }
      }
      addKpi({
        key: "pulls",
        label: "Pulls",
        primaryNodes: mb.countPartsNodes(prPrimary),
        secondaryNodes: prSub.length > 0 ? mb.countPartsNodes(prSub) : [],
        href: summary.pulls.href,
        onClick: () => openMainSurface(mb, "pulls", summary.pulls.href, doc),
      });
    }

    // 4. Issues KPI (GitHub)
    if (summary.issues.show) {
      const issuePrimary =
        summary.issues.openTotal !== null
          ? mb.countPartsNodes([{ number: mb.formatInteger(summary.issues.openTotal) }, " open"])
          : mb.countPartsNodes([{ number: mb.formatInteger(summary.issues.opened) }, " opened"]);
      /** @type {Array<MetabrowserCountParts[number]>} */
      const issueSub = [];
      if (summary.issues.opened > 0 || summary.issues.closed > 0) {
        issueSub.push(
          { number: mb.formatInteger(summary.issues.opened) },
          " opened ",
          { separator: "·", spoken: ", " },
          " ",
          { number: mb.formatInteger(summary.issues.closed) },
          " closed",
        );
      }
      addKpi({
        key: "issues",
        label: "Issues",
        primaryNodes: issuePrimary,
        secondaryNodes: issueSub.length > 0 ? mb.countPartsNodes(issueSub) : [],
        href: summary.issues.href,
        external: Boolean(summary.issues.href),
        tip:
          summary.issues.bounded && summary.issues.coversSinceLabel
            ? `Opened and closed counts cover GitHub events since ${summary.issues.coversSinceLabel}.`
            : null,
      });
    }

    // 5. Branches & Releases/Tags KPI
    /** @type {Array<MetabrowserCountParts[number]>} */
    const refParts = [
      { number: mb.formatInteger(summary.refs.branchesCount) },
      summary.refs.branchesCount === 1 ? " branch" : " branches",
    ];
    if (summary.refs.releasesCount !== null) {
      refParts.push(
        " ",
        { separator: "·", spoken: ", " },
        " ",
        { number: mb.formatInteger(summary.refs.releasesCount) },
        summary.refs.releasesCount === 1 ? " release" : " releases",
      );
    } else {
      refParts.push(
        " ",
        { separator: "·", spoken: ", " },
        " ",
        { number: mb.formatInteger(summary.refs.tagsCount) },
        summary.refs.tagsCount === 1 ? " tag" : " tags",
      );
    }
    addKpi({
      key: "refs",
      label: summary.refs.releasesCount !== null ? "Branches & Releases" : "Branches & Tags",
      primaryNodes: mb.countPartsNodes(refParts),
    });

    // 6. Net Default-Branch Churn KPI (strictly when window <= 90d)
    if (summary.churn.requested) {
      if (
        summary.churn.state === "ready" &&
        summary.churn.files !== null &&
        summary.churn.additions !== null &&
        summary.churn.deletions !== null
      ) {
        /** @type {Array<Node | string>} */
        const churnNodes = [];
        if (
          typeof mb.changeSizeLine === "function" &&
          typeof mb.changeSizeLineNodes === "function"
        ) {
          churnNodes.push(
            ...mb.changeSizeLineNodes(mb.changeSizeLine({ files: summary.churn.files })),
          );
        } else {
          churnNodes.push(
            ...mb.countPartsNodes([
              { number: mb.formatInteger(summary.churn.files) },
              summary.churn.files === 1 ? " file changed" : " files changed",
            ]),
          );
        }
        /** @type {Array<Node | string>} */
        const lineStatNodes = [];
        if (typeof mb.changeLine === "function" && typeof mb.changeLineNodes === "function") {
          lineStatNodes.push(
            ...mb.changeLineNodes(
              mb.changeLine({
                statuses: [],
                additions: summary.churn.additions,
                deletions: summary.churn.deletions,
              }),
            ),
          );
        } else {
          lineStatNodes.push(
            doc.createTextNode(
              `+${mb.formatInteger(summary.churn.additions)} −${mb.formatInteger(summary.churn.deletions)}`,
            ),
          );
        }
        addKpi({
          key: "churn",
          label: "Net Churn",
          primaryNodes: churnNodes,
          secondaryNodes: lineStatNodes,
          tip: summary.churn.exact
            ? "Net default-branch diff across this window."
            : "Approximate net default-branch diff across this window.",
        });
      } else if (summary.churn.note) {
        addKpi({
          key: "churn",
          label: "Net Churn",
          primaryNodes: [doc.createTextNode(summary.churn.note)],
        });
      }
    }

    kpiGrid.replaceChildren(...cards);

    // Proportional horizontal CSS velocity bars (zero Chart.js)
    /** @type {HTMLElement[]} */
    const velRows = [];
    if (summary.pulls.show && summary.pulls.bars.total > 0) {
      const row = doc.createElement("div");
      row.className = "folder-activity-velocity-row";
      const label = doc.createElement("span");
      label.className = "folder-activity-velocity-label";
      label.textContent = "PR velocity";
      const track = doc.createElement("div");
      track.className = "folder-activity-velocity-track";
      track.setAttribute("role", "img");
      track.setAttribute(
        "aria-label",
        `Pull requests: ${mb.formatInteger(summary.pulls.merged)} merged, ${mb.formatInteger(summary.pulls.opened)} opened, ${mb.formatInteger(summary.pulls.closed)} closed`,
      );
      const segs = [
        {
          cls: "merged",
          pct: summary.pulls.bars.mergedPct,
          count: summary.pulls.merged,
          name: "Merged",
        },
        {
          cls: "opened",
          pct: summary.pulls.bars.openedPct,
          count: summary.pulls.opened,
          name: "Opened",
        },
        {
          cls: "closed",
          pct: summary.pulls.bars.closedPct,
          count: summary.pulls.closed,
          name: "Closed",
        },
      ];
      for (const seg of segs) {
        if (seg.count <= 0) {
          continue;
        }
        const span = doc.createElement("span");
        span.className = `folder-activity-velocity-seg folder-activity-velocity-seg-${seg.cls}`;
        span.style.setProperty("--seg-width", `${Math.max(4, seg.pct)}%`);
        span.setAttribute("data-tip-text", `${seg.name}: ${mb.formatInteger(seg.count)}`);
        track.append(span);
      }
      const legend = doc.createElement("span");
      legend.className = "folder-activity-velocity-legend";
      legend.append(
        ...mb.countPartsNodes([
          { number: mb.formatInteger(summary.pulls.merged) },
          " merged ",
          { separator: "·", spoken: ", " },
          " ",
          { number: mb.formatInteger(summary.pulls.opened) },
          " opened",
          ...(summary.pulls.closed > 0
            ? [
                " ",
                { separator: "·", spoken: ", " },
                " ",
                { number: mb.formatInteger(summary.pulls.closed) },
                " closed",
              ]
            : []),
        ]),
      );
      row.append(label, track, legend);
      velRows.push(row);
    }

    if (summary.issues.show && summary.issues.bars.total > 0) {
      const row = doc.createElement("div");
      row.className = "folder-activity-velocity-row";
      const label = doc.createElement("span");
      label.className = "folder-activity-velocity-label";
      label.textContent = "Issue velocity";
      const track = doc.createElement("div");
      track.className = "folder-activity-velocity-track";
      track.setAttribute("role", "img");
      track.setAttribute(
        "aria-label",
        `Issues: ${mb.formatInteger(summary.issues.opened)} opened, ${mb.formatInteger(summary.issues.closed)} closed`,
      );
      if (summary.issues.opened > 0) {
        const span = doc.createElement("span");
        span.className = "folder-activity-velocity-seg folder-activity-velocity-seg-opened";
        span.style.setProperty("--seg-width", `${Math.max(4, summary.issues.bars.openedPct)}%`);
        span.setAttribute("data-tip-text", `Opened: ${mb.formatInteger(summary.issues.opened)}`);
        track.append(span);
      }
      if (summary.issues.closed > 0) {
        const span = doc.createElement("span");
        span.className = "folder-activity-velocity-seg folder-activity-velocity-seg-merged";
        span.style.setProperty("--seg-width", `${Math.max(4, summary.issues.bars.closedPct)}%`);
        span.setAttribute("data-tip-text", `Closed: ${mb.formatInteger(summary.issues.closed)}`);
        track.append(span);
      }
      const legend = doc.createElement("span");
      legend.className = "folder-activity-velocity-legend";
      legend.append(
        ...mb.countPartsNodes([
          { number: mb.formatInteger(summary.issues.opened) },
          " opened ",
          { separator: "·", spoken: ", " },
          " ",
          { number: mb.formatInteger(summary.issues.closed) },
          " closed",
          ...(summary.issues.coversSinceLabel
            ? [" ", { separator: "·", spoken: ", " }, ` since ${summary.issues.coversSinceLabel}`]
            : []),
        ]),
      );
      row.append(label, track, legend);
      velRows.push(row);
    }
    velocityWrap.replaceChildren(...velRows);
    velocityWrap.hidden = velRows.length === 0;

    // Charts row: Commit Cadence Histogram (clickable bars) + 7-bar Mon–Sun Weekday Chart
    const cadenceCard = doc.createElement("div");
    cadenceCard.className = "folder-activity-chart-card folder-activity-cadence-card";
    const cadenceHead = doc.createElement("div");
    cadenceHead.className = "folder-activity-chart-head";
    const cadenceTitle = doc.createElement("h2");
    cadenceTitle.className = "section-heading folder-activity-chart-heading";
    cadenceTitle.innerHTML = headingTallyHtml(
      "Commit Cadence",
      summary.cadence.totalCommits > 0 ? mb.formatInteger(summary.cadence.totalCommits) : null,
    );
    const cadenceHint = doc.createElement("span");
    cadenceHint.className = "folder-activity-chart-hint";
    cadenceHint.textContent = "Click a bar to narrow feed";
    cadenceHead.append(cadenceTitle, cadenceHint);
    cadenceCard.append(
      cadenceHead,
      renderTimelineCaption(doc, summary.cadence.caption, {
        className: "folder-activity-cadence-caption",
      }),
    );

    if (summary.cadence.buckets.length > 0) {
      const timelineWrap = doc.createElement("div");
      timelineWrap.className = "pulse-timeline folder-activity-timeline";

      const chart = doc.createElement("div");
      chart.className = "folder-activity-cadence-chart";
      chart.style.setProperty("--cadence-buckets", String(summary.cadence.buckets.length));
      chart.setAttribute("role", "group");
      const unitPlural = describeBucketUnitPlural(
        summary.cadence.unit,
        summary.cadence.buckets.length,
        summary.cadence.bucketStep,
        summary.cadence.buckets,
      );
      chart.setAttribute(
        "aria-label",
        `${summary.cadence.caption} across ${mb.formatInteger(summary.cadence.buckets.length)} ${unitPlural}`,
      );
      paintTimelineBars(doc, chart, summary.cadence.buckets, {
        slotClass: "folder-activity-cadence-slot",
        barClass: "folder-activity-bar",
        activeBarClass: "folder-activity-bar-active",
        zeroBarClass: "folder-activity-bar-zero",
        createSlot: (targetDoc, bucket) => {
          const slot = targetDoc.createElement("button");
          slot.type = "button";
          slot.className = bucket.selected
            ? "folder-activity-cadence-slot selected"
            : "folder-activity-cadence-slot";
          slot.setAttribute("data-bucket-start", bucket.start);
          slot.setAttribute("data-bucket-end", bucket.end);
          if (bucket.selected) {
            slot.setAttribute("aria-current", "true");
            slot.setAttribute("data-selected", "true");
          }
          slot.setAttribute("aria-label", bucket.tooltip);
          slot.addEventListener("click", () => {
            if (
              activeBucket &&
              activeBucket.start === bucket.start &&
              activeBucket.end === bucket.end
            ) {
              activeBucket = null;
            } else {
              activeBucket = Object.freeze({
                start: bucket.start,
                end: bucket.end,
                label: bucket.label,
              });
            }
            acquireUpdates();
            repaint();
          });
          return slot;
        },
      });
      const axis = renderTimelineAxis(doc, summary.cadence.ticks, {
        className: "folder-activity-axis-labels",
      });
      timelineWrap.append(chart, axis);
      cadenceCard.append(timelineWrap);
    }

    const weekdayCard = doc.createElement("div");
    weekdayCard.className = "folder-activity-chart-card folder-activity-weekday-card";
    const weekdayHead = doc.createElement("div");
    weekdayHead.className = "folder-activity-chart-head";
    const weekdayTitle = doc.createElement("h2");
    weekdayTitle.className = "section-heading folder-activity-chart-heading";
    weekdayTitle.textContent = "By Weekday";
    weekdayHead.append(weekdayTitle);
    weekdayCard.append(
      weekdayHead,
      renderTimelineCaption(doc, summary.weekdays.caption, {
        className: "folder-activity-weekday-caption",
      }),
    );

    if (summary.weekdays.pending) {
      const pending = mb.createLoadingProgress("missing", "Loading weekday distribution");
      pending.classList.add("folder-activity-weekday-pending");
      weekdayCard.append(pending);
    } else {
      const wChart = doc.createElement("div");
      wChart.className = "folder-activity-weekday-chart";
      wChart.setAttribute("role", "img");
      wChart.setAttribute("aria-label", "Commits by day of week, Monday through Sunday");
      for (const day of summary.weekdays.days) {
        const col = doc.createElement("div");
        col.className = "folder-activity-weekday-col";
        col.setAttribute("data-weekday", day.label);
        col.setAttribute("data-tip-text", day.tooltip);
        const slot = doc.createElement("span");
        slot.className = "folder-activity-weekday-slot";
        const bar = doc.createElement("span");
        bar.className =
          day.commits > 0
            ? "folder-activity-bar folder-activity-bar-active"
            : "folder-activity-bar folder-activity-bar-zero";
        bar.style.setProperty("--bar-height", `${day.heightPct}%`);
        slot.append(bar);
        const lbl = doc.createElement("span");
        lbl.className = "folder-activity-weekday-label";
        lbl.textContent = day.label;
        col.append(slot, lbl);
        wChart.append(col);
      }
      weekdayCard.append(wChart);
    }

    chartsGrid.replaceChildren(cadenceCard, weekdayCard);
  }

  /**
   * Paint Band 2A: Collapsible Releases (or Tags offline), preserving release actor avatar `<img>`
   * DOM nodes across repaints and rendering lazy inert KPress release notes on demand.
   *
   * @param {import("./activity-model.js").ActivityViewDescription["releases"]} releases
   * @param {string} revisionKey
   */
  function paintReleases(releases, revisionKey) {
    if (revisionKey !== currentReleaseRevisionKey) {
      const suffix = `\0${revisionKey}`;
      for (const key of [...releaseNotesCache.keys()]) {
        if (!key.endsWith(suffix)) {
          releaseNotesCache.delete(key);
        }
      }
      currentReleaseRevisionKey = revisionKey;
    }
    if (releases.items.length === 0) {
      releasesSection.hidden = true;
      for (const entry of releaseDomCache.values()) {
        entry.li.remove();
      }
      releaseDomCache.clear();
      return;
    }
    releasesSection.hidden = false;
    const sectionLabel = releases.source === "tags" ? "Recent Tags" : "Recent Releases";
    releasesToggle.innerHTML = headingTallyHtml(
      sectionLabel,
      releases.total > 0 ? mb.formatInteger(releases.total) : null,
    );
    releasesToggle.setAttribute("aria-expanded", releasesExpanded ? "true" : "false");
    releasesBody.hidden = !releasesExpanded;
    if (!releasesExpanded) {
      return;
    }

    /** @type {Set<string>} */
    const activeIds = new Set();
    /** @type {HTMLLIElement[]} */
    const ordered = [];

    for (const rel of releases.items) {
      activeIds.add(rel.id);
      const avatarUrl = rel.actor?.avatarUrl ?? null;
      let cached = releaseDomCache.get(rel.id);
      if (!cached || cached.avatarUrl !== avatarUrl) {
        cached?.li.remove();
        const li = doc.createElement("li");
        li.className = "folder-activity-release-item";
        li.setAttribute("data-release-id", rel.id);

        const row = doc.createElement("div");
        row.className = "folder-activity-release-row";

        const lead = doc.createElement("div");
        lead.className = "folder-activity-release-lead";

        const actorWrap = doc.createElement("span");
        actorWrap.className = "folder-activity-release-actor";
        if (rel.actor) {
          actorWrap.append(
            mb.actorIdentity(rel.actor.name, {
              avatar: avatarUrl,
              className: "folder-activity-actor",
              loading: "eager",
            }),
          );
        } else {
          actorWrap.hidden = true;
        }

        const actions = doc.createElement("div");
        actions.className = "folder-activity-release-actions";

        row.append(lead, actorWrap, actions);

        const notesHost = doc.createElement("div");
        notesHost.id = `${instanceId}-release-notes-${++releaseNotesIdSequence}`;
        notesHost.className = "folder-activity-release-notes";
        notesHost.hidden = true;

        li.append(row, notesHost);
        cached = {
          li,
          avatarUrl,
          actorWrap,
          metaSig: "",
          notesSig: "",
          notesBtn: null,
          notesHost,
        };
        releaseDomCache.set(rel.id, cached);
      }

      // Patch actor name in place without recreating the `<img>` node!
      if (rel.actor) {
        const nameNode = cached.actorWrap.querySelector(".actor-name");
        if (nameNode && nameNode.textContent !== rel.actor.name) {
          nameNode.textContent = rel.actor.name;
        }
        cached.actorWrap.hidden = false;
      } else {
        cached.actorWrap.hidden = true;
      }

      const isNotesOpen = expandedReleaseIds.has(rel.id);
      const metaSig = JSON.stringify({
        tagName: rel.tagName,
        title: rel.title,
        isLatest: rel.isLatest,
        isPrerelease: rel.isPrerelease,
        publishedEpoch: rel.publishedEpoch,
        hasNotes: rel.hasNotes,
        isNotesOpen,
        pinnableRef: canPin ? rel.pinnableRef : null,
        externalUrl: rel.externalUrl,
        commitHref: rel.commitHref,
      });

      if (metaSig !== cached.metaSig) {
        cached.metaSig = metaSig;
        const row = cached.li.firstElementChild;
        const lead = row?.children[0];
        const actions = row?.children[2];
        if (lead && actions) {
          /** @type {Node[]} */
          const leadNodes = [];
          const tagChip = doc.createElement("code");
          tagChip.className = "folder-activity-tag-chip";
          tagChip.textContent = rel.tagName;
          leadNodes.push(tagChip);

          if (rel.title && rel.title !== rel.tagName) {
            const titleSpan = doc.createElement("span");
            titleSpan.className = "folder-activity-release-title";
            titleSpan.textContent = rel.title;
            leadNodes.push(titleSpan);
          }

          if (rel.isLatest) {
            const badge = doc.createElement("span");
            badge.className = "file-header-badge folder-activity-badge-success";
            badge.textContent = "Latest";
            leadNodes.push(badge);
          } else if (rel.isPrerelease) {
            const badge = doc.createElement("span");
            badge.className = "file-header-badge folder-activity-badge-warning";
            badge.textContent = "Pre-release";
            leadNodes.push(badge);
          }
          lead.replaceChildren(...leadNodes);

          /** @type {Node[]} */
          const actionNodes = [];
          if (rel.hasNotes) {
            const notesBtn = doc.createElement("button");
            notesBtn.type = "button";
            notesBtn.className =
              "section-disclosure-trigger disclosure-toggle folder-activity-release-notes-toggle";
            notesBtn.setAttribute("aria-expanded", isNotesOpen ? "true" : "false");
            notesBtn.setAttribute("aria-controls", cached.notesHost.id);
            notesBtn.textContent = "Release notes";
            notesBtn.addEventListener("click", () => {
              if (expandedReleaseIds.has(rel.id)) {
                expandedReleaseIds.delete(rel.id);
                repaint();
              } else {
                expandedReleaseIds.add(rel.id);
                void loadReleaseNotes(rel, currentReleaseRevisionKey);
              }
            });
            cached.notesBtn = notesBtn;
            actionNodes.push(notesBtn);
          }
          if (canPin && rel.pinnableRef) {
            const pinRef = rel.pinnableRef;
            const pinBtn = doc.createElement("button");
            pinBtn.type = "button";
            pinBtn.className = "btn folder-activity-pin-btn";
            pinBtn.textContent = "View tag";
            pinBtn.addEventListener("click", () => {
              void pinToRef(pinRef);
            });
            actionNodes.push(pinBtn);
          } else if (rel.commitHref) {
            const commitHref = rel.commitHref;
            const commitLink = doc.createElement("a");
            commitLink.className = "folder-activity-action-link";
            commitLink.setAttribute("href", commitHref);
            commitLink.textContent = "Commit";
            commitLink.addEventListener("click", (event) => {
              const mouse = /** @type {MouseEvent} */ (event);
              if (!isPlainPrimaryClick(mouse)) {
                return;
              }
              if (
                typeof mb.navigation?.openRoute === "function" &&
                mb.navigation.openRoute(commitHref)
              ) {
                mouse.preventDefault();
              }
            });
            actionNodes.push(commitLink);
          }
          if (rel.externalUrl) {
            const extLink = doc.createElement("a");
            extLink.className = "folder-activity-action-link";
            extLink.setAttribute("href", rel.externalUrl);
            extLink.setAttribute("target", "_blank");
            extLink.setAttribute("rel", "noopener noreferrer");
            extLink.textContent = "GitHub";
            actionNodes.push(extLink);
          }
          if (rel.publishedEpoch !== null) {
            actionNodes.push(
              mb.ageLabel(rel.publishedEpoch, {
                style: "relative",
                className: "folder-activity-release-age",
                tip: exactTimestampTip(mb, rel.publishedEpoch),
              }),
            );
          }
          actions.replaceChildren(...actionNodes);
        }
      }

      // Render expanded release notes body
      const cacheKey = `${rel.id}\0${currentReleaseRevisionKey}`;
      let noteState = isNotesOpen ? (releaseNotesCache.get(cacheKey) ?? null) : null;
      if (isNotesOpen && !noteState) {
        void loadReleaseNotes(rel, currentReleaseRevisionKey, { repaintOnStart: false });
        noteState = releaseNotesCache.get(cacheKey) ?? null;
      }
      const notesSig = JSON.stringify([
        isNotesOpen,
        isNotesOpen ? currentReleaseRevisionKey : "",
        noteState?.status ?? null,
        noteState?.truncated ?? false,
        noteState?.html ? noteState.html.length : 0,
      ]);
      if (notesSig !== cached.notesSig) {
        cached.notesSig = notesSig;
        if (!isNotesOpen) {
          cached.notesHost.hidden = true;
          cached.notesHost.replaceChildren();
        } else {
          cached.notesHost.hidden = false;
          if (!noteState || noteState.status === "loading") {
            const loading = mb.createLoadingProgress("missing", "Loading release notes");
            cached.notesHost.replaceChildren(loading);
          } else if (
            noteState.status === "ready" &&
            noteState.html &&
            typeof window !== "undefined" &&
            window.MetabrowserInertHtml
          ) {
            const inert = window.MetabrowserInertHtml;
            const article = doc.createElement("article");
            article.className = "kpress kpress-inert";
            article.append(
              inert.kpressProse(
                inert.sanitizeHtml(noteState.html, noteState.linkBase ?? "about:blank"),
                doc,
              ),
            );
            const kpressHost = doc.createElement("div");
            kpressHost.className = "metabrowser-kpress-host folder-activity-release-prose";
            kpressHost.append(article);
            /** @type {Node[]} */
            const bodyNodes = [kpressHost];
            if (noteState.truncated) {
              const trunc = doc.createElement("p");
              trunc.className = "folder-activity-release-trunc";
              trunc.textContent = "Release notes truncated.";
              bodyNodes.push(trunc);
            }
            cached.notesHost.replaceChildren(...bodyNodes);
          } else if (rel.notesExcerpt) {
            const p = doc.createElement("p");
            p.className = "folder-activity-release-excerpt";
            p.textContent = rel.notesExcerpt;
            cached.notesHost.replaceChildren(p);
          } else {
            const p = doc.createElement("p");
            p.className = "folder-activity-release-excerpt";
            p.textContent = "Release notes are unavailable.";
            cached.notesHost.replaceChildren(p);
          }
        }
      }

      ordered.push(cached.li);
    }

    for (const [id, entry] of [...releaseDomCache.entries()]) {
      if (!activeIds.has(id)) {
        entry.li.remove();
        releaseDomCache.delete(id);
      }
    }
    for (let i = 0; i < ordered.length; i += 1) {
      const want = ordered[i];
      const current = releasesList.children[i] ?? null;
      if (current !== want) {
        releasesList.insertBefore(want, current);
      }
    }
    while (releasesList.children.length > ordered.length) {
      releasesList.lastElementChild?.remove();
    }
  }

  /** @param {import("./activity-model.js").ActivityViewDescription["branches"]} branches */
  function paintBranches(branches) {
    if (branches.items.length === 0) {
      branchesSection.hidden = true;
      branchesList.replaceChildren();
      lastBranchesSig = "";
      return;
    }
    branchesSection.hidden = false;
    const sig = JSON.stringify([branchesExpanded, canPin, branches]);
    if (sig === lastBranchesSig) {
      return;
    }
    lastBranchesSig = sig;
    branchesToggle.innerHTML = headingTallyHtml(
      "Active Branches",
      branches.total > 0 ? mb.formatInteger(branches.total) : null,
    );
    branchesToggle.setAttribute("aria-expanded", branchesExpanded ? "true" : "false");
    branchesBody.hidden = !branchesExpanded;
    if (!branchesExpanded) {
      return;
    }

    /** @type {HTMLLIElement[]} */
    const rows = [];
    for (const br of branches.items) {
      const li = doc.createElement("li");
      li.className = "folder-activity-branch-item";
      li.setAttribute("data-branch-name", br.name);

      const lead = doc.createElement("div");
      lead.className = "folder-activity-branch-lead";

      const icon = doc.createElement("span");
      icon.className = "folder-activity-inline-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.innerHTML = mb.pulseGlyph("gitBranch");

      const nameEl = doc.createElement("code");
      nameEl.className = "folder-activity-branch-name";
      nameEl.textContent = br.name;

      lead.append(icon, nameEl);

      if (br.isDefault) {
        const badge = doc.createElement("span");
        badge.className = "file-header-badge folder-activity-badge-info";
        badge.textContent = "Default";
        lead.append(badge);
      }

      const shaLink = doc.createElement("a");
      shaLink.className = "folder-activity-branch-sha";
      shaLink.setAttribute("href", br.commitHref);
      const shaCode = doc.createElement("code");
      shaCode.className = "git-commit-sha";
      shaCode.textContent = br.shortOid;
      shaLink.append(shaCode);
      shaLink.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        if (
          typeof mb.navigation?.openRoute === "function" &&
          mb.navigation.openRoute(br.commitHref)
        ) {
          mouse.preventDefault();
        }
      });
      lead.append(shaLink);

      const end = doc.createElement("div");
      end.className = "folder-activity-branch-end";

      for (const pr of br.pulls) {
        const prLink = doc.createElement("a");
        prLink.className = `chip folder-activity-pr-chip folder-activity-pr-chip-${pr.state}`;
        prLink.setAttribute("href", pr.href);
        prLink.setAttribute("data-tip-text", `#${pr.number} ${pr.title}`);
        prLink.textContent = `#${mb.formatInteger(pr.number)}`;
        prLink.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (!isPlainPrimaryClick(mouse)) {
            return;
          }
          if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(pr.href)) {
            mouse.preventDefault();
          }
        });
        end.append(prLink);
      }

      if (canPin && br.pinnableRef) {
        const pinRef = br.pinnableRef;
        const pinBtn = doc.createElement("button");
        pinBtn.type = "button";
        pinBtn.className = "btn folder-activity-pin-btn";
        pinBtn.textContent = "View branch";
        pinBtn.addEventListener("click", () => {
          void pinToRef(pinRef);
        });
        end.append(pinBtn);
      }

      if (br.updatedEpoch !== null) {
        end.append(
          mb.ageLabel(br.updatedEpoch, {
            style: "relative",
            className: "folder-activity-branch-age",
            tip: exactTimestampTip(mb, br.updatedEpoch),
          }),
        );
      }

      li.append(lead, end);
      rows.push(li);
    }
    branchesList.replaceChildren(...rows);
  }

  /** @param {import("./activity-model.js").ActivityViewDescription["feed"]} feed */
  function paintFeedBand(feed) {
    const totalCount = feed.kindChips.find((c) => c.id === "all")?.count ?? 0;
    feedHeading.innerHTML = headingTallyHtml(
      "Activity Feed",
      totalCount > 0 ? mb.formatInteger(totalCount) : null,
    );

    const coverageSig = JSON.stringify([feed.coverageSummary, feed.coverage]);
    if (coverageSig !== lastCoverageSig) {
      lastCoverageSig = coverageSig;
      if (feed.coverageSummary) {
        coverageBar.textContent = feed.coverageSummary;
        coverageBar.hidden = false;
      } else {
        coverageBar.textContent = "";
        coverageBar.hidden = true;
      }
    }

    const chipsSig = JSON.stringify(feed.kindChips);
    if (chipsSig !== lastKindChipsSig) {
      lastKindChipsSig = chipsSig;
      if (filterControls) {
        kindChipsBar.innerHTML = filterControls.groupHtml({
          key: "activity-kind",
          select: "one",
          layout: "wrap",
          label: "Filter activity by kind",
          className: "folder-activity-kind-group",
          options: feed.kindChips.map((chip) => ({
            value: chip.id,
            label: chip.count > 0 ? `${chip.label} ${mb.formatInteger(chip.count)}` : chip.label,
            className: "folder-activity-kind-chip",
          })),
          value: activeKindGroup,
        });
      }
    }

    // Update `mb.objects.mountList` reactive collection when rows, freshness, emptyText, or error changed.
    const nextFreshness = feed.loading
      ? "pending"
      : feed.error
        ? "error"
        : (updatesHandle?.freshness() ?? "current");
    const shouldNotify =
      feed.rows !== lastFeedRowsRef ||
      nextFreshness !== currentFeedFreshness ||
      feed.emptyText !== lastFeedEmptyText ||
      JSON.stringify(feed.error) !== JSON.stringify(lastFeedError);

    lastFeedRowsRef = feed.rows;
    currentFeedRows = feed.rows;
    currentFeedFreshness = nextFreshness;
    lastFeedEmptyText = feed.emptyText;
    lastFeedError = feed.error;

    if (shouldNotify) {
      notifyFeedCollection();
    }

    if (feed.hasMore) {
      paginationText.textContent = `Showing ${mb.formatInteger(feed.rows.length)} items`;
      loadMoreBtn.disabled = loadingMore;
      paginationRow.hidden = false;
    } else {
      paginationRow.hidden = true;
    }
  }

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen ||
      (typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true);
    const pulseSnap = pulseHandle?.get() ?? null;
    const updatesSnap = updatesHandle?.get() ?? null;
    const ghSnap = ghActivityHandle?.get() ?? null;
    const metaSnap =
      metaHandle?.get() ??
      (isGithub ? (mb.objects.get({ type: "repository", id: "root" }) ?? null) : null);

    const pulseError = pulseHandle?.error() ?? (pulseHandle?.freshness() === "error" ? true : null);
    const updatesError =
      updatesHandle?.error() ?? (updatesHandle?.freshness() === "error" ? true : null);
    const ghError = ghActivityHandle
      ? (ghActivityHandle.error() ?? (ghActivityHandle.freshness() === "error" ? true : null))
      : null;
    const updatesLoading = Boolean(
      updatesHandle &&
        (updatesHandle.freshness() === "pending" || updatesHandle.freshness() === "absent") &&
        !updatesSnap,
    );

    const desc = describeActivityView(
      pulseSnap,
      updatesSnap,
      ghSnap,
      metaSnap,
      refsSnapshot,
      {
        window: activeWindow,
        scope: activeScope,
        kindGroup: activeKindGroup,
        actorFilter,
        activeBucket,
      },
      {
        isGithub,
        repoContext:
          typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : undefined,
        formatInteger: mb.formatInteger,
        shortCommit: mb.shortCommit,
        pulseError,
        updatesError,
        ghError,
        updatesLoading,
        pinStale,
      },
    );

    // On GitHub repos that settle without GitHub releases (offline/signed-out/no releases),
    // fall back lazily to `/api/source/refs?kind=tag`.
    if (isGithub && !tagRefsLoaded && !pinStale && desc.releases.source === "none") {
      const ghFresh = ghActivityHandle ? ghActivityHandle.freshness() : "pending";
      const metaFresh = metaHandle?.freshness() ?? "current";
      const ghSettled = ghFresh !== "absent" && ghFresh !== "pending" && !desc.freshness.refreshing;
      const metaSettled = metaFresh !== "absent" && metaFresh !== "pending";
      if (ghSettled && metaSettled) {
        void loadTagRefs();
      }
    }

    paintChoiceGroups(desc.defaultBranch);
    paintActiveFilterChips(desc);
    paintFreshness(desc.freshness);
    paintGitHubNotice(desc.githubNotice);

    if (desc.status === "loading") {
      contentEl.hidden = true;
      const loading = mb.createLoadingProgress("missing", "Loading repository activity");
      loading.classList.add("folder-activity-loading");
      stateSlot.replaceChildren(loading);
      stateSlot.hidden = false;
      return;
    }

    if (desc.status === "not_repo" || desc.status === "empty") {
      contentEl.hidden = true;
      const empty = doc.createElement("p");
      empty.className = "folder-activity-empty";
      empty.textContent =
        desc.status === "not_repo"
          ? "This folder is not a Git repository."
          : "No commits yet in this repository.";
      stateSlot.replaceChildren(empty);
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    if (desc.status === "error") {
      contentEl.hidden = true;
      const alert = doc.createElement("div");
      alert.className = "notice folder-activity-notice";
      alert.setAttribute("data-severity", "error");
      alert.setAttribute("role", "alert");
      const msg = doc.createElement("span");
      msg.textContent = desc.errorMessage ?? "Could not load repository activity.";
      alert.append(msg);
      if (desc.errorRetryable && pulseHandle) {
        const retry = doc.createElement("button");
        retry.type = "button";
        retry.className = "btn";
        retry.textContent = "Retry";
        retry.addEventListener("click", () => {
          void pulseHandle?.refresh().catch(() => {});
        });
        alert.append(retry);
      }
      stateSlot.replaceChildren(alert);
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    stateSlot.hidden = true;
    stateSlot.replaceChildren();
    contentEl.hidden = false;

    const ghRevKey =
      ghSnap &&
      typeof ghSnap === "object" &&
      typeof (/** @type {Record<string, unknown>} */ (ghSnap).revision) === "string"
        ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (ghSnap).revision)
        : ghActivityHandle && ghActivityHandle.freshness() === "pending"
          ? currentReleaseRevisionKey
          : metaSnap &&
              typeof metaSnap === "object" &&
              typeof (/** @type {Record<string, unknown>} */ (metaSnap).revision) === "string"
            ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (metaSnap).revision)
            : "initial";

    paintBand1Summary(desc);
    paintReleases(desc.releases, ghRevKey);
    paintBranches(desc.branches);
    highlightsBand.hidden = desc.releases.items.length === 0 && desc.branches.items.length === 0;
    paintFeedBand(desc.feed);

    if (scrollToReleasesPending && !releasesSection.hidden) {
      scrollToReleasesPending = false;
      if (typeof releasesSection.scrollIntoView === "function") {
        releasesSection.scrollIntoView({ block: "start" });
      }
    }

    resolveInitial();
  }

  // ── Counterpart URL switching while active ────────────────────────────
  /** @param {boolean} active */
  const handleActiveChange = (active) => {
    if (disposed) {
      return;
    }
    const corner = findCounterpartCorner();
    if (!corner || typeof mb.mountCounterpart !== "function") {
      return;
    }
    if (active) {
      claimedCounterpart = true;
      void mb.mountCounterpart(corner, currentPathname(), { view: "activity" });
    } else if (claimedCounterpart) {
      claimedCounterpart = false;
      void mb.mountCounterpart(corner, currentPathname(), { releaseView: "activity" });
    }
  };
  const unsubActive =
    typeof mb.viewState?.subscribeActive === "function"
      ? mb.viewState.subscribeActive(container, handleActiveChange)
      : () => {};

  // ── Live fragment handoff & pin-changed listener ──────────────────────
  /** @param {Event} event */
  const onNavigationFragment = (event) => {
    if (disposed) {
      return;
    }
    const detail = /** @type {CustomEvent<{target?: {path?: string, fragment?: string}}>} */ (event)
      .detail;
    const target = detail?.target;
    if (!target || (target.path || "") !== "") {
      return;
    }
    const parsed = parseActivityFragment(target.fragment);
    if (!parsed.matched) {
      return;
    }
    let changed = false;
    if (parsed.actor !== actorFilter) {
      actorFilter = parsed.actor;
      acquireUpdates();
      changed = true;
    }
    if (parsed.section === "releases") {
      releasesExpanded = true;
      scrollToReleasesPending = true;
      changed = true;
    }
    if (changed) {
      repaint();
    }
  };
  const onPinChanged = () => {
    pinChangedEventSeen = true;
    repaint();
  };
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("metabrowser:navigation-fragment", onNavigationFragment);
    window.addEventListener("metabrowser:pin-changed", onPinChanged);
  }

  acquirePulse();
  syncBranchesForGhActivity();
  acquireUpdates();
  if (!isGithub) {
    void loadTagRefs();
  }
  repaint();

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let readyTimer;
  const ready = Promise.all([
    stylesReady,
    mountListPromise,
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
    clearTimeout(readyTimer);
    refsController?.abort();
    refsController = null;
    resolveInitial();
    unbindToolbarControls();
    unbindKindControls();
    unsubActive();
    if (claimedCounterpart) {
      claimedCounterpart = false;
      const corner = findCounterpartCorner();
      if (
        corner &&
        corner.isConnected !== false &&
        currentPathname() === mountedPagePath &&
        typeof mb.mountCounterpart === "function"
      ) {
        void mb.mountCounterpart(corner, mountedPagePath, { releaseView: "activity" });
      }
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:navigation-fragment", onNavigationFragment);
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    loadingMore = false;
    feedListHandle?.dispose();
    feedListHandle = null;
    feedCollectionListeners.clear();
    unsubPulse();
    pulseHandle?.release();
    pulseHandle = null;
    unsubUpdates();
    updatesHandle?.release();
    updatesHandle = null;
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityHandle = null;
    unsubMeta();
    metaHandle?.release();
    releaseDomCache.clear();
    releaseNotesCache.clear();
    expandedReleaseIds.clear();
    mb.tooltip?.hide?.(container);
  }

  return Object.freeze({
    ready,
    async refresh() {
      if (disposed) {
        return false;
      }
      inManualRefresh = true;
      try {
        /** @type {Promise<unknown>[]} */
        const jobs = [];
        if (pulseHandle) {
          jobs.push(pulseHandle.refresh().catch(() => undefined));
        }
        if (ghActivityHandle) {
          jobs.push(ghActivityHandle.refresh({ retry: true }).catch(() => undefined));
        }
        if (metaHandle) {
          jobs.push(metaHandle.refresh().catch(() => undefined));
        }
        if (!isGithub || tagRefsLoaded) {
          jobs.push(loadTagRefs().catch(() => undefined));
        }
        await Promise.all(jobs);
        // Refresh updates once after GitHub activity settles so freshly fetched items appear immediately.
        if (!disposed && updatesHandle) {
          if (lastSeenGhRevision) {
            lastRefreshedUpdatesForGhRev = lastSeenGhRevision;
          }
          await updatesHandle.refresh().catch(() => undefined);
        }
      } finally {
        inManualRefresh = false;
      }
      if (!disposed) {
        repaint();
      }
      return true;
    },
    dispose,
  });
}
