// Lazy-loaded `Activity` (`Y`) root folder view: 4-band repository activity surface.
//
// Band 1: Pulse Summary (KPI strip, PR/Issue velocity bars, clickable commit-cadence
//         histogram, and 7-bar Mon–Sun weekday chart).
// Band 2: Standalone collapsible Releases section (GitHub releases ONLY, never plain Git
//         tags) backed by cached paginated `GET/POST /api/plugin/github/releases{-refresh}`
//         with inline "Show all" / "Load more", standalone `mb.refChip(..., { kind: "tag",
//         menu: "inline" })`, and lazy KPress-sanitized release notes.
// Band 3: Dedicated collapsible two-column Branches and Tags section (`Branches | Tags`,
//         50/50 at >= 52rem, stacked narrow) populated for both local Git and GitHub repos
//         using standalone `mb.refChip(..., { menu: "inline" })` and `source-ref-selector.js`
//         row + line-2 linked-PR anatomy (zero ad-hoc "View branch"/"View tag" buttons).
// Band 4: Unified News Feed mounted on `mb.objects.mountList` (kind filter chips with exact
//         pre-kind counts, honest source coverage bar, day-grouped rows with `.git-ref` and
//         `.git-commit-sha` pills, inline clumped member expansion, and `Load more`).
//
// Loads `activity.css` on demand, routes `.view-header-end[data-counterpart]` to
// `view: "activity"` while active, preserves avatar `<img>` nodes across repaints, and
// wires into the shell's single navigation Refresh (`refresh() => Promise<true>`).

import {
  ACTIVITY_CHURN_WINDOWS,
  ACTIVITY_DEFAULT_WINDOW,
  ACTIVITY_FEED_PAGE_LIMIT,
  ACTIVITY_REFS_COLUMN_INITIAL_LIMIT,
  ACTIVITY_RELEASES_PREVIEW_LIMIT,
  ACTIVITY_WINDOWS,
  describeActivityView,
  describeFeedRow,
  extractActiveBranchNames,
  findActivityKindGroup,
  formatActivityFragment,
  formatLocalDaySection,
  isActivityWindow,
  parseActivityFragment,
  safeHttpUrl,
  safeRelativeHref,
} from "./activity-model.js";
import {
  buildActivityMemberList,
  createPreservedActorState,
  exactTimestampTip,
  headingTallyHtml,
  patchPreservedActorIdentity,
} from "./pulse-digest-rows.js";
import { paintPulseKpiStrip } from "./pulse-kpi-strip.js";
import {
  canRequestCommitBars,
  describeBucketUnitPlural,
  paintTimelineBars,
  renderStackedCommitChart,
  renderTimelineAxis,
  renderTimelineCaption,
} from "./pulse-timeline-chart.js";

const FIRST_PAINT_WAIT_MS = 100;
const PULL_MORE_TIP_LIMIT = 5;
let activityInstanceSequence = 0;
let releaseNotesIdSequence = 0;
/**
 * Shared `pullStateIcon` helper once lazily loaded via `mb.loadPullStateIcon()`, reused
 * across Activity mounts so Band 3 branch linked-PR lines use the exact Pulls state glyphs.
 *
 * @type {MetabrowserGithubPullStateIcon | null}
 */
let loadedPullStateIcon = null;
/** @type {Promise<MetabrowserGithubPullStateIcon | null> | null} */
let loadingPullStateIcon = null;

/**
 * Lazily load the shared `pullStateIcon` helper through the SDK so `folder` stays decoupled
 * from optional provider plugins.
 *
 * @param {MetabrowserPublicSdk} mb
 * @returns {Promise<MetabrowserGithubPullStateIcon | null>}
 */
function ensurePullStateIcon(mb) {
  if (loadedPullStateIcon) {
    return Promise.resolve(loadedPullStateIcon);
  }
  if (loadingPullStateIcon) {
    return loadingPullStateIcon;
  }
  if (typeof mb.loadPullStateIcon !== "function") {
    return Promise.resolve(null);
  }
  loadingPullStateIcon = Promise.resolve(mb.loadPullStateIcon())
    .then((fn) => {
      if (typeof fn === "function") {
        loadedPullStateIcon = fn;
        return fn;
      }
      return null;
    })
    .catch(() => null)
    .finally(() => {
      loadingPullStateIcon = null;
    });
  return loadingPullStateIcon;
}

/**
 * Build a `.git-ref` chip via the SDK `mb.refChip` helper (falling back cleanly if a stripped
 * browserless test mock omits `mb.refChip`).
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {string} name
 * @param {NonNullable<Parameters<MetabrowserPublicSdk["refChip"]>[1]>} options
 * @returns {HTMLElement}
 */
function createRefChipElement(mb, doc, name, options) {
  if (typeof mb.refChip === "function") {
    return mb.refChip(name, options);
  }
  const kind = options.kind === "tag" ? "tag" : options.kind === "remote" ? "remote" : "local";
  const el = doc.createElement(options.menu === "inline" ? "button" : "span");
  el.className =
    options.menu === "inline"
      ? `git-ref git-ref-${kind} git-ref-action disclosure-toggle`
      : `git-ref git-ref-${kind}`;
  const label = doc.createElement("span");
  label.className = "git-ref-label";
  label.textContent = options.label ?? name;
  el.append(label);
  return el;
}

/**
 * Render a pull request title using `mb.titleNodes` (regular conventional-commit prefix,
 * bold title) when available, falling back to plain text nodes.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {string} title
 * @returns {Array<Node | string>}
 */
function renderPullTitleNodes(mb, doc, title) {
  if (typeof mb.titleNodes === "function") {
    return mb.titleNodes(title);
  }
  return [doc.createTextNode(title)];
}

/**
 * Extract `"owner/name"` for `mb.refChip(..., { repository })` on GitHub roots, or `undefined`.
 *
 * @param {Window["METABROWSER_REPOSITORY_CONTEXT"] | null | undefined} repoCtx
 * @returns {string | undefined}
 */
function githubOriginSlug(repoCtx) {
  if (!isGithubRepoRoot(repoCtx) || !repoCtx) {
    return undefined;
  }
  return `${repoCtx.owner}/${repoCtx.name}`;
}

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

/**
 * Live getter for the cached `"github-contributors"` snapshot per object store so `"event"` and
 * `"update"` wide-row views registered once on `mb.objects` always normalize feed actors against
 * the latest cached GitHub attributions & aliases without double-registering views.
 *
 * @type {WeakMap<NonNullable<MetabrowserPublicSdk["objects"]>, () => unknown>}
 */
const feedContributorsSnapshotByStore = new WeakMap();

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

    const refSlot = doc.createElement("span");
    refSlot.className = "folder-activity-feed-ref";
    refSlot.hidden = true;

    const shaEl = doc.createElement("code");
    shaEl.className = "git-commit-sha folder-activity-feed-sha";
    shaEl.hidden = true;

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
    frame.slots.title.replaceChildren(titleText, refSlot, shaEl, pillEl);
    frame.slots.meta.replaceChildren(actorSlot, badgeEl, detailEl);
    frame.slots.trail.replaceChildren(ageSlot);

    const actorState = createPreservedActorState();
    let lastIcon = "";
    let lastRefSig = "";
    let lastDetailSig = "";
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

      // Render branch/tag refs and commit SHAs in News Feed rows through shared `.git-ref`
      // (static `menu: false` inside clickable `<a>` rows) and `.git-commit-sha` primitives.
      const titleRef = desc.type === "event" ? desc.refPill : null;
      const titleRefSig = titleRef ? `${titleRef.kind}\0${titleRef.label}` : "";
      if (titleRefSig !== lastRefSig) {
        lastRefSig = titleRefSig;
        if (titleRef) {
          refSlot.replaceChildren(
            createRefChipElement(mb, doc, titleRef.name, {
              label: titleRef.label,
              kind: titleRef.kind,
              menu: false,
            }),
          );
          refSlot.hidden = false;
        } else {
          refSlot.replaceChildren();
          refSlot.hidden = true;
        }
      }

      if (desc.commitSha) {
        shaEl.textContent = desc.commitSha;
        shaEl.hidden = false;
      } else {
        shaEl.textContent = "";
        shaEl.hidden = true;
      }

      const showPlainPill = Boolean(desc.pill && !titleRef && !desc.commitSha);
      if (showPlainPill && desc.pill) {
        pillEl.textContent = desc.pill;
        pillEl.hidden = false;
      } else {
        pillEl.textContent = "";
        pillEl.hidden = true;
      }

      // Preserve actor avatar `<img>` DOM node whenever `avatarUrl` is unchanged, normalizing
      // canonical GitHub display name and `@login` uniformly via `patchPreservedActorIdentity`.
      const hasActor = patchPreservedActorIdentity(
        mb,
        doc,
        actorSlot,
        actorState,
        {
          name: desc.actorName,
          login: desc.actorLogin,
          avatarUrl: desc.avatarUrl,
        },
        {
          className: "folder-activity-actor",
          loginClassName: "pulse-digest-actor-login",
          showLogin: true,
          loading: "eager",
        },
      );
      actorSlot.hidden = !hasActor;

      badgeEl.textContent = desc.badge;
      badgeEl.className = `file-header-badge folder-activity-kind-badge folder-activity-badge-${desc.tone}`;

      const metaRef = desc.type === "update" ? desc.refPill : desc.baseRef;
      const detailSig = JSON.stringify([
        desc.type,
        metaRef ? [metaRef.kind, metaRef.label] : null,
        desc.detailText,
      ]);
      if (detailSig !== lastDetailSig) {
        lastDetailSig = detailSig;
        if (metaRef) {
          const chip = createRefChipElement(mb, doc, metaRef.name, {
            label: metaRef.label,
            kind: metaRef.kind,
            menu: false,
          });
          if (desc.type === "event" && desc.baseRef) {
            detailEl.replaceChildren(doc.createTextNode("into "), chip);
          } else {
            detailEl.replaceChildren(chip);
          }
          detailEl.hidden = false;
        } else if (desc.detailText) {
          detailEl.textContent = desc.detailText;
          detailEl.hidden = false;
        } else {
          detailEl.replaceChildren();
          detailEl.hidden = true;
        }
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
        actorState.identityEl = null;
        actorState.loginEl = null;
        actorState.avatarUrl = null;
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
            githubContributorsSnapshot: feedContributorsSnapshotByStore.get(store)?.() ?? null,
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

  const repoCtx = typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : null;
  const isGithub =
    options.isGithub !== undefined ? options.isGithub === true : isGithubRepoRoot(repoCtx);
  const githubRepoSlug = isGithub ? githubOriginSlug(repoCtx) : undefined;
  const isMirror = Boolean(
    typeof window !== "undefined" &&
      !window.METABROWSER_SOURCE_CHECKOUT &&
      window.METABROWSER_SOURCE_PIN &&
      typeof doc.querySelector === "function" &&
      doc.querySelector(".header-path[data-mirror-location]"),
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
  /** @type {"auto" | "commits" | "cadence"} */
  let cadenceMode = "auto";

  let releasesExpanded = true;
  let releasesShowAll = false;
  let releasesLoadingMore = false;
  let refsExpanded = true;
  let branchesShowAll = false;
  let tagsShowAll = false;
  let scrollToReleasesPending = initialFragment.section === "releases";
  let scrollToRefsPending = initialFragment.section === "refs";
  let disposed = false;
  let claimedCounterpart = false;
  let loadingMore = false;
  let pullIconsRequested = false;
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
            cadenceMode = "auto";
            acquirePulse();
            syncCommitBarsForPulse();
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
            cadenceMode = "auto";
            acquirePulse();
            syncCommitBarsForPulse();
            acquireUpdates();
            repaint();
          }
        },
      })
    : () => {};

  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "folder-activity-notice-slot";
  noticeSlot.hidden = true;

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
  const unbindChartsControls = filterControls
    ? filterControls.bind(chartsGrid, {
        onChange(key, value, select) {
          if (select !== "one" || key !== "activity-cadence-mode") {
            return;
          }
          if (value === "commits") {
            cadenceMode = "commits";
            if (activeBucket !== null) {
              activeBucket = null;
              acquireUpdates();
            }
            repaint();
          } else if (value === "cadence") {
            cadenceMode = "cadence";
            repaint();
          }
        },
      })
    : () => {};
  summaryBand.append(kpiGrid, velocityWrap, chartsGrid);

  // Band 2: Standalone Collapsible Releases (GitHub releases ONLY; never plain Git tags)
  const instanceId = `folder-activity-${++activityInstanceSequence}`;
  const releasesSection = doc.createElement("section");
  releasesSection.className =
    "folder-activity-band folder-activity-section folder-activity-releases";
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
  const releasesFooter = doc.createElement("div");
  releasesFooter.className = "folder-activity-releases-footer";
  releasesFooter.hidden = true;
  releasesBody.append(releasesList, releasesFooter);
  releasesSection.append(releasesHeading, releasesBody);

  // Band 3: Dedicated Two-Column Branches and Tags Section (Branches | Tags)
  const refsSection = doc.createElement("section");
  refsSection.className = "folder-activity-band folder-activity-section folder-activity-refs";
  refsSection.setAttribute("data-section", "activity-refs");
  const refsToggleId = `${instanceId}-refs-toggle`;
  const refsBodyId = `${instanceId}-refs-body`;
  refsSection.setAttribute("aria-labelledby", refsToggleId);
  const refsHeading = doc.createElement("h2");
  refsHeading.className = "section-heading folder-activity-section-heading";
  const refsToggle = doc.createElement("button");
  refsToggle.type = "button";
  refsToggle.id = refsToggleId;
  refsToggle.className =
    "section-disclosure-trigger disclosure-toggle folder-activity-section-toggle";
  refsToggle.setAttribute("aria-expanded", "true");
  refsToggle.setAttribute("aria-controls", refsBodyId);
  refsToggle.addEventListener("click", () => {
    refsExpanded = !refsExpanded;
    repaint();
  });
  refsHeading.append(refsToggle);
  const refsBody = doc.createElement("div");
  refsBody.id = refsBodyId;
  refsBody.className = "folder-activity-section-body";

  const refsGrid = doc.createElement("div");
  refsGrid.className = "folder-activity-refs-grid";

  const branchesCol = doc.createElement("div");
  branchesCol.className = "folder-activity-refs-col folder-activity-refs-branches";
  branchesCol.setAttribute("data-refs-column", "branches");
  const branchesColHeading = doc.createElement("h3");
  branchesColHeading.className = "section-heading folder-activity-refs-col-heading";
  const branchesList = doc.createElement("ul");
  branchesList.className = "folder-activity-refs-list folder-activity-branches-list";
  const branchesColFooter = doc.createElement("div");
  branchesColFooter.className = "folder-activity-refs-col-footer";
  branchesColFooter.hidden = true;
  branchesCol.append(branchesColHeading, branchesList, branchesColFooter);

  const tagsCol = doc.createElement("div");
  tagsCol.className = "folder-activity-refs-col folder-activity-refs-tags";
  tagsCol.setAttribute("data-refs-column", "tags");
  const tagsColHeading = doc.createElement("h3");
  tagsColHeading.className = "section-heading folder-activity-refs-col-heading";
  const tagsList = doc.createElement("ul");
  tagsList.className = "folder-activity-refs-list folder-activity-tags-list";
  const tagsColFooter = doc.createElement("div");
  tagsColFooter.className = "folder-activity-refs-col-footer";
  tagsColFooter.hidden = true;
  tagsCol.append(tagsColHeading, tagsList, tagsColFooter);

  refsGrid.append(branchesCol, tagsCol);
  refsBody.append(refsGrid);
  refsSection.append(refsHeading, refsBody);

  // Band 4: Full News Feed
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

  contentEl.append(summaryBand, releasesSection, refsSection, feedBand);
  root.append(toolbar, noticeSlot, stateSlot, contentEl);
  container.replaceChildren(root);

  // ── Shared projection handles ─────────────────────────────────────────
  /** @type {MetabrowserProjectionHandle | null} */
  let pulseHandle = null;
  /** @type {() => void} */
  let unsubPulse = () => {};
  let pulseKey = "";

  /** @type {MetabrowserProjectionHandle | null} */
  let commitBarsHandle = null;
  /** @type {() => void} */
  let unsubCommitBars = () => {};
  let commitBarsKey = "";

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

  /** @type {MetabrowserProjectionHandle | null} */
  let releasesHandle = null;
  if (isGithub) {
    try {
      releasesHandle = mb.objects.projection({ name: "github-releases" });
    } catch {
      // Fall back cleanly to repo-metadata / github-activity preview when store omits projection.
      releasesHandle = null;
    }
  }
  const unsubReleases = releasesHandle ? releasesHandle.subscribe(() => repaint()) : () => {};

  /** @type {MetabrowserProjectionHandle | null} */
  let githubContributorsHandle = null;
  if (isGithub) {
    try {
      githubContributorsHandle = mb.objects.projection({ name: "github-contributors" });
    } catch {
      githubContributorsHandle = null;
    }
  }
  const readGithubContributorsSnap = () => githubContributorsHandle?.get() ?? null;
  if (mb.objects) {
    feedContributorsSnapshotByStore.set(mb.objects, readGithubContributorsSnap);
  }
  const unsubGithubContributors = githubContributorsHandle
    ? githubContributorsHandle.subscribe(() => repaint())
    : () => {};

  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  // ── Preserved DOM caches (avatar `<img>` survival across repaints) ────
  /**
   * @type {Map<string, {
   *   li: HTMLLIElement,
   *   actorWrap: HTMLSpanElement,
   *   actorState: import("./pulse-digest-rows.js").PreservedActorState,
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
  let lastReleasesFooterSig = "";
  let lastRefsSig = "";
  let lastKindChipsSig = "";
  let lastCoverageSig = "";
  let lastFeedRowsRef = /** @type {readonly MetabrowserObjectRecord[] | null} */ (null);
  let lastFeedGhContributorsRef = /** @type {unknown} */ (null);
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
  /** @type {Set<() => void>} */
  const activeChildDisposers = new Set();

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
    let closed = false;
    /** @type {readonly unknown[] | null} */
    let loadedSummaries = null;
    /** @type {() => void} */
    let unsubContributors = () => {};
    const loading = mb.createLoadingProgress("missing", "Loading activity details");
    host.replaceChildren(loading);

    const rowObj = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
    const paintMembers = () => {
      if (closed || disposed || !loadedSummaries) {
        return;
      }
      const list = buildActivityMemberList(mb, doc, loadedSummaries, {
        githubContributorsSnapshot: readGithubContributorsSnap(),
      });
      /** @type {Node[]} */
      const nodes = [list];
      if (rowObj.members_truncated === true) {
        const note = doc.createElement("p");
        note.className = "folder-activity-child-note";
        note.textContent = "Additional items in this group are omitted.";
        nodes.push(note);
      }
      host.replaceChildren(...nodes);
    };

    const cleanup = () => {
      if (closed) {
        return;
      }
      closed = true;
      activeChildDisposers.delete(cleanup);
      controller.abort();
      unsubContributors();
      unsubContributors = () => {};
    };
    activeChildDisposers.add(cleanup);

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
        if (closed || controller.signal.aborted || disposed) {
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
        loadedSummaries = summaries;
        paintMembers();
        if (githubContributorsHandle) {
          unsubContributors();
          unsubContributors = githubContributorsHandle.subscribe(() => {
            paintMembers();
          });
        }
      })
      .catch(() => {
        if (closed || controller.signal.aborted || disposed) {
          return;
        }
        const errEl = doc.createElement("p");
        errEl.className = "folder-activity-child-empty";
        errEl.textContent = "Could not load group details.";
        host.replaceChildren(errEl);
      });

    return cleanup;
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
      syncCommitBarsForPulse();
      syncBranchesForGhActivity();
      repaint();
    });
  }

  function releaseCommitBars() {
    unsubCommitBars();
    unsubCommitBars = () => {};
    commitBarsHandle?.release();
    commitBarsHandle = null;
    commitBarsKey = "";
  }

  function syncCommitBarsForPulse() {
    if (disposed || pinChangedEventSeen) {
      return;
    }
    const pulseSnap = pulseHandle?.get() ?? null;
    if (!canRequestCommitBars(pulseSnap)) {
      if (commitBarsHandle) {
        releaseCommitBars();
      }
      return;
    }
    const params = {
      window: activeWindow,
      scope: activeScope,
      sync: "0",
    };
    const nextKey = JSON.stringify(params);
    if (commitBarsHandle && nextKey === commitBarsKey) {
      return;
    }
    releaseCommitBars();
    commitBarsKey = nextKey;
    try {
      commitBarsHandle = mb.objects.projection({ name: "git-pulse-commits", params });
      unsubCommitBars = commitBarsHandle.subscribe(() => repaint());
    } catch {
      commitBarsHandle = null;
      commitBarsKey = "";
    }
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
   * Fetch `/api/source/refs?kind=branch` and `/api/source/refs?kind=tag` in parallel so Band 3
   * (`Branches and Tags`) carries exact chooser metadata (`local`/`remote`/`tag` kind,
   * `default`/`checked_out`/`current` badges, commit SHAs, timestamps, and cached PR links)
   * for both local-only and GitHub repositories with zero extra GitHub API calls.
   */
  async function loadRefs() {
    if (disposed || pinChangedEventSeen) {
      return;
    }
    refsController?.abort();
    const controller = new AbortController();
    refsController = controller;

    /** @param {"branch" | "tag"} kind */
    const readKind = async (kind) => {
      try {
        const res = await fetchImpl(`/api/source/refs?kind=${kind}`, {
          method: "GET",
          headers: { Accept: "application/json" },
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok || controller.signal.aborted || disposed) {
          return null;
        }
        const body = await res.json();
        if (controller.signal.aborted || disposed) {
          return null;
        }
        return body && typeof body === "object" && Array.isArray(body.refs) ? body.refs : [];
      } catch {
        return null;
      }
    };

    const [branches, tags] = await Promise.all([readKind("branch"), readKind("tag")]);
    if (controller.signal.aborted || disposed) {
      return;
    }
    refsSnapshot = {
      branches: branches ?? refsSnapshot.branches,
      tags: tags ?? refsSnapshot.tags,
    };
    repaint();
  }

  async function loadNextReleasesPage() {
    if (disposed || releasesLoadingMore || !releasesHandle) {
      return;
    }
    const snap = releasesHandle.get();
    const rec =
      snap && typeof snap === "object" ? /** @type {Record<string, unknown>} */ (snap) : null;
    const nextAfter =
      typeof rec?.next_after === "string" && rec.next_after.length > 0 ? rec.next_after : null;
    if (rec?.backing === "releases" && rec?.truncated === true && nextAfter === null) {
      return;
    }
    releasesLoadingMore = true;
    repaint();
    try {
      if (nextAfter) {
        await releasesHandle.refresh({ after: nextAfter });
      } else {
        await releasesHandle.refresh({ retry: true });
      }
    } catch {
      // Stale cursors restart cleanly from page 1 inside the projection.
    } finally {
      releasesLoadingMore = false;
      if (!disposed) {
        repaint();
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
    /** @type {import("./pulse-kpi-strip.js").PulseKpiItem[]} */
    const kpiItems = [];

    /**
     * Queue one shared `.pulse-kpi` tally card (optionally interactive link/button).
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
      kpiItems.push({
        ...cfg,
        className: `folder-activity-kpi-${cfg.key}`,
      });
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

    // 5. Releases KPI (GitHub only when releases exist; expands & scrolls to Releases section)
    if (summary.refs.releasesCount !== null && summary.refs.releasesCount > 0) {
      addKpi({
        key: "releases",
        label: "Releases",
        primaryNodes: mb.countPartsNodes([
          { number: mb.formatInteger(summary.refs.releasesCount) },
          summary.refs.releasesCount === 1 ? " release" : " releases",
        ]),
        href: "/view/#activity-releases",
        onClick: () => {
          releasesExpanded = true;
          repaint();
          if (typeof releasesSection.scrollIntoView === "function") {
            releasesSection.scrollIntoView({ block: "start" });
          }
        },
      });
    }

    // 6. Branches & Tags KPI (all repos; expands & scrolls to Branches and Tags section)
    /** @type {Array<MetabrowserCountParts[number]>} */
    const refParts = [
      { number: mb.formatInteger(summary.refs.branchesCount) },
      summary.refs.branchesCount === 1 ? " branch" : " branches",
      " ",
      { separator: "·", spoken: ", " },
      " ",
      { number: mb.formatInteger(summary.refs.tagsCount) },
      summary.refs.tagsCount === 1 ? " tag" : " tags",
    ];
    addKpi({
      key: "refs",
      label: "Branches & Tags",
      primaryNodes: mb.countPartsNodes(refParts),
      href: "/view/#activity-refs",
      onClick: () => {
        refsExpanded = true;
        repaint();
        if (typeof refsSection.scrollIntoView === "function") {
          refsSection.scrollIntoView({ block: "start" });
        }
      },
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

    paintPulseKpiStrip(doc, kpiGrid, kpiItems, {
      itemClassName: "folder-activity-kpi",
      ariaLabel: "Repository activity key metrics",
    });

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

    // Charts row: Commit Cadence Histogram / Stacked Commit Bars + 7-bar Mon–Sun Weekday Chart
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
    cadenceHead.append(cadenceTitle);

    const showingStackedCommits = summary.cadenceMode === "commits" && summary.commitBars.available;
    if (summary.commitBars.available && filterControls) {
      const controlsWrap = doc.createElement("div");
      controlsWrap.className = "folder-activity-chart-controls";
      controlsWrap.innerHTML = filterControls.groupHtml({
        key: "activity-cadence-mode",
        select: "one",
        layout: "joined",
        label: "Commit timeline style",
        options: [
          { value: "commits", label: "Per commit" },
          { value: "cadence", label: "By period" },
        ],
        value: summary.cadenceMode,
      });
      cadenceHead.append(controlsWrap);
    } else if (!showingStackedCommits) {
      const cadenceHint = doc.createElement("span");
      cadenceHint.className = "folder-activity-chart-hint";
      cadenceHint.textContent = "Click a bar to narrow feed";
      cadenceHead.append(cadenceHint);
    }
    cadenceCard.append(cadenceHead);

    if (showingStackedCommits) {
      cadenceCard.append(
        renderStackedCommitChart(doc, summary.commitBars, {
          compact: false,
          mb,
          className: "folder-activity-timeline",
          chartClassName: "folder-activity-commit-bars",
          captionClassName: "folder-activity-cadence-caption",
          axisClassName: "folder-activity-axis-labels",
        }),
      );
    } else {
      cadenceCard.append(
        renderTimelineCaption(doc, summary.cadence.caption, {
          className: "folder-activity-cadence-caption",
        }),
      );

      if (summary.cadence.buckets.length > 0) {
        const timelineWrap = doc.createElement("div");
        timelineWrap.className = "pulse-timeline folder-activity-timeline";
        timelineWrap.setAttribute("data-timeline-mode", "bucketed");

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
   * Paint Band 2: Standalone collapsible Releases section (GitHub releases ONLY; never plain
   * Git tags), preserving release actor avatar `<img>` DOM nodes across repaints, rendering
   * standalone `mb.refChip(..., { kind: "tag", menu: "inline" })` chips, lazy inert KPress
   * release notes, and inline "Show all" / "Load more" controls backed by `"github-releases"`.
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
      releasesFooter.hidden = true;
      releasesFooter.replaceChildren();
      lastReleasesFooterSig = "";
      for (const entry of releaseDomCache.values()) {
        entry.li.remove();
      }
      releaseDomCache.clear();
      return;
    }
    releasesSection.hidden = false;
    const tallyNumber =
      releases.totalCount !== null
        ? releases.totalCount
        : releases.cachedCount > 0
          ? releases.cachedCount
          : releases.items.length;
    releasesToggle.innerHTML = headingTallyHtml(
      "Releases",
      tallyNumber > 0 ? mb.formatInteger(tallyNumber) : null,
    );
    releasesToggle.setAttribute("aria-expanded", releasesExpanded ? "true" : "false");
    releasesBody.hidden = !releasesExpanded;
    if (!releasesExpanded) {
      return;
    }

    const visibleItems = releasesShowAll
      ? releases.items
      : releases.items.slice(0, ACTIVITY_RELEASES_PREVIEW_LIMIT);

    /** @type {Set<string>} */
    const activeIds = new Set();
    /** @type {HTMLLIElement[]} */
    const ordered = [];

    for (const rel of visibleItems) {
      activeIds.add(rel.id);
      let cached = releaseDomCache.get(rel.id);
      if (!cached) {
        const li = doc.createElement("li");
        li.className = "folder-activity-release-item";
        li.setAttribute("data-release-id", rel.id);

        const row = doc.createElement("div");
        row.className = "folder-activity-release-row";

        const lead = doc.createElement("div");
        lead.className = "folder-activity-release-lead";

        const actorWrap = doc.createElement("span");
        actorWrap.className = "folder-activity-release-actor";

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
          actorWrap,
          actorState: createPreservedActorState(),
          metaSig: "",
          notesSig: "",
          notesBtn: null,
          notesHost,
        };
        releaseDomCache.set(rel.id, cached);
      }

      // Patch actor identity in place via `patchPreservedActorIdentity` without recreating `<img>`.
      const hasActor = rel.actor
        ? patchPreservedActorIdentity(mb, doc, cached.actorWrap, cached.actorState, rel.actor, {
            className: "folder-activity-actor",
            loginClassName: "pulse-digest-actor-login",
            showLogin: true,
            loading: "eager",
          })
        : patchPreservedActorIdentity(mb, doc, cached.actorWrap, cached.actorState, {
            name: null,
          });
      cached.actorWrap.hidden = !hasActor;

      const isNotesOpen = expandedReleaseIds.has(rel.id);
      const metaSig = JSON.stringify({
        tagName: rel.tagName,
        title: rel.title,
        isLatest: rel.isLatest,
        isPrerelease: rel.isPrerelease,
        isDraft: rel.isDraft,
        publishedEpoch: rel.publishedEpoch,
        hasNotes: rel.hasNotes,
        isNotesOpen,
        pinnableRef: rel.pinnableRef,
        isCurrentTag: rel.isCurrentTag,
        externalUrl: rel.externalUrl,
      });

      if (metaSig !== cached.metaSig) {
        cached.metaSig = metaSig;
        const row = cached.li.firstElementChild;
        const lead = row?.children[0];
        const actions = row?.children[2];
        if (lead && actions) {
          /** @type {Node[]} */
          const leadNodes = [];
          leadNodes.push(
            createRefChipElement(mb, doc, rel.tagName, {
              label: rel.tagName,
              kind: "tag",
              ref: rel.pinnableRef,
              repository: githubRepoSlug,
              current: rel.isCurrentTag,
              menu: "inline",
            }),
          );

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
          } else if (rel.isDraft) {
            const badge = doc.createElement("span");
            badge.className = "file-header-badge folder-activity-badge-neutral";
            badge.textContent = "Draft";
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

    // Inline "Show all" / "Load more" footer backed by GET/POST /api/plugin/github/releases{-refresh}
    const hiddenPreviewCount = releases.items.length - visibleItems.length;
    const atCacheCap = releases.backing === "releases" && releases.truncated && !releases.hasMore;
    const needsShowAll =
      !releasesShowAll &&
      (hiddenPreviewCount > 0 || releases.hasMore || (!releases.complete && !atCacheCap));
    const needsLoadMore =
      releasesShowAll &&
      !atCacheCap &&
      (releases.hasMore || (!releases.complete && releasesHandle !== null && !releases.refreshing));
    const showCapCaption = atCacheCap && !needsShowAll;
    const showFooter = needsShowAll || needsLoadMore || showCapCaption || releases.refreshing;
    const footerSig = JSON.stringify([
      showFooter,
      needsShowAll,
      needsLoadMore,
      showCapCaption,
      visibleItems.length,
      releases.backing,
      releases.totalCount,
      releases.cachedCount,
      releases.hasMore,
      releases.complete,
      releases.truncated,
      releases.refreshing,
      releasesLoadingMore,
    ]);
    if (footerSig !== lastReleasesFooterSig) {
      lastReleasesFooterSig = footerSig;
      if (!showFooter) {
        releasesFooter.hidden = true;
        releasesFooter.replaceChildren();
      } else {
        /** @type {Node[]} */
        const footerNodes = [];
        if (showCapCaption && !releases.refreshing) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-activity-releases-count";
          const word = visibleItems.length === 1 ? "release" : "releases";
          countSpan.textContent = `Showing the latest ${mb.formatInteger(visibleItems.length)} ${word}`;
          footerNodes.push(countSpan);
        } else if (releases.totalCount !== null && releases.totalCount > visibleItems.length) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-activity-releases-count";
          countSpan.textContent = `Showing ${mb.formatInteger(visibleItems.length)} of ${mb.formatInteger(releases.totalCount)} releases`;
          footerNodes.push(countSpan);
        } else if (!releases.refreshing) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-activity-releases-count";
          countSpan.textContent = `Showing ${mb.formatInteger(visibleItems.length)} releases`;
          footerNodes.push(countSpan);
        }

        if (releases.refreshing) {
          footerNodes.push(mb.createLoadingProgress("updating", "Loading full release history"));
        }

        if (needsShowAll) {
          const showAllBtn = doc.createElement("button");
          showAllBtn.type = "button";
          showAllBtn.className = "btn folder-activity-releases-show-all";
          showAllBtn.textContent =
            releases.totalCount !== null
              ? `Show all ${mb.formatInteger(releases.totalCount)} releases`
              : "Show all releases";
          showAllBtn.addEventListener("click", () => {
            releasesShowAll = true;
            if (!releases.complete && releases.backing !== "releases" && releasesHandle) {
              void releasesHandle.refresh({ retry: false }).catch(() => {});
            }
            repaint();
          });
          footerNodes.push(showAllBtn);
        } else if (needsLoadMore) {
          const moreBtn = doc.createElement("button");
          moreBtn.type = "button";
          moreBtn.className = "btn folder-activity-releases-load-more";
          moreBtn.textContent = "Load more";
          moreBtn.disabled = releasesLoadingMore;
          moreBtn.addEventListener("click", () => {
            void loadNextReleasesPage();
          });
          footerNodes.push(moreBtn);
          if (releasesLoadingMore) {
            footerNodes.push(mb.createLoadingProgress("updating", "Loading more releases"));
          }
        }

        releasesFooter.replaceChildren(...footerNodes);
        releasesFooter.hidden = false;
      }
    }
  }

  /**
   * Build `source-ref-selector.js`-matching line-2 linked PR element for a branch row:
   * `pullStateIcon` + bold title (via `mb.titleNodes`) + `#N` + `+K` when multiple PRs share
   * the branch head.
   *
   * @param {import("./activity-model.js").ActivityBranchItem} br
   * @returns {HTMLAnchorElement}
   */
  function buildBranchPullLine(br) {
    const [first] = br.pulls;
    const others = Math.max(0, br.pullsTotal - 1);
    const link = doc.createElement("a");
    link.className = "folder-activity-ref-pull";
    link.setAttribute("href", first.href);
    link.setAttribute("data-pull-number", String(first.number));
    link.setAttribute("data-pull-state", first.state);

    /** @type {string[]} */
    const tipParts = [`#${first.number} ${first.title}`];
    if (others > 0) {
      const named = br.pulls
        .slice(1, 1 + PULL_MORE_TIP_LIMIT)
        .map((pull) => `${pull.title} #${pull.number}`);
      const rest = others - named.length;
      if (named.length > 0) {
        tipParts.push(`Also ${named.join(", ")}${rest > 0 ? `, and ${rest} more` : ""}`);
      } else {
        tipParts.push(`and ${others} more pull request${others === 1 ? "" : "s"}`);
      }
    }
    link.setAttribute("data-tip-text", tipParts.join(" · "));

    const iconSlot = doc.createElement("span");
    iconSlot.className = "folder-activity-ref-pull-icon";
    iconSlot.setAttribute("data-pull-state", first.state);
    if (loadedPullStateIcon) {
      iconSlot.append(loadedPullStateIcon(first.state, { named: true }));
    } else {
      iconSlot.setAttribute("aria-hidden", "true");
      iconSlot.innerHTML = mb.pulseGlyph("pull");
    }

    const titleSpan = doc.createElement("span");
    titleSpan.className = "folder-activity-ref-pull-title";
    titleSpan.append(...renderPullTitleNodes(mb, doc, first.title));

    const numSpan = doc.createElement("span");
    numSpan.className = "source-ref-selector-pull-number folder-activity-ref-pull-number";
    numSpan.textContent = `#${mb.formatInteger(first.number)}`;

    link.append(iconSlot, titleSpan, numSpan);
    if (others > 0) {
      const moreSpan = doc.createElement("span");
      moreSpan.className = "folder-activity-ref-pull-more";
      moreSpan.textContent = `+${mb.formatInteger(others)}`;
      moreSpan.setAttribute(
        "aria-label",
        `and ${others} more pull request${others === 1 ? "" : "s"}`,
      );
      link.append(moreSpan);
    }

    link.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!isPlainPrimaryClick(mouse)) {
        return;
      }
      if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(first.href)) {
        mouse.preventDefault();
      }
    });
    return link;
  }

  /**
   * Paint Band 3: Dedicated two-column `Branches and Tags` section (`Branches | Tags`, 50/50 at
   * `@container activity-pane >= 52rem`, stacked narrow) using standalone `mb.refChip(..., {
   * menu: "inline" })`, `.source-ref-selector-badge`, right-aligned `.git-commit-sha` and
   * `mb.ageLabel`, and `source-ref-selector.js`'s line-2 linked PR anatomy.
   *
   * @param {import("./activity-model.js").ActivityViewDescription["branches"]} branches
   * @param {import("./activity-model.js").ActivityViewDescription["tags"]} tags
   */
  function paintRefsSection(branches, tags) {
    if (branches.items.length === 0 && tags.items.length === 0) {
      refsSection.hidden = true;
      branchesList.replaceChildren();
      tagsList.replaceChildren();
      branchesColFooter.hidden = true;
      tagsColFooter.hidden = true;
      lastRefsSig = "";
      return;
    }
    refsSection.hidden = false;

    const hasPulls = branches.items.some((br) => br.pulls.length > 0);
    if (hasPulls && !loadedPullStateIcon && !pullIconsRequested) {
      pullIconsRequested = true;
      void ensurePullStateIcon(mb).then((fn) => {
        if (fn && !disposed) {
          lastRefsSig = "";
          repaint();
        }
      });
    }

    const sig = JSON.stringify([
      refsExpanded,
      branchesShowAll,
      tagsShowAll,
      Boolean(loadedPullStateIcon),
      branches,
      tags,
    ]);
    if (sig === lastRefsSig) {
      return;
    }
    lastRefsSig = sig;

    /** @type {string[]} */
    const tallyParts = [];
    if (branches.total > 0) {
      tallyParts.push(
        `${mb.formatInteger(branches.total)} ${branches.total === 1 ? "branch" : "branches"}`,
      );
    }
    if (tags.total > 0) {
      tallyParts.push(`${mb.formatInteger(tags.total)} ${tags.total === 1 ? "tag" : "tags"}`);
    }
    refsToggle.innerHTML = headingTallyHtml(
      "Branches and Tags",
      tallyParts.length > 0 ? tallyParts.join(", ") : null,
    );
    refsToggle.setAttribute("aria-expanded", refsExpanded ? "true" : "false");
    refsBody.hidden = !refsExpanded;
    if (!refsExpanded) {
      return;
    }

    // ── Left column: Branches ──
    branchesColHeading.innerHTML = headingTallyHtml(
      "Branches",
      branches.total > 0 ? mb.formatInteger(branches.total) : null,
    );
    const visibleBranches = branchesShowAll
      ? branches.items
      : branches.items.slice(0, ACTIVITY_REFS_COLUMN_INITIAL_LIMIT);
    /** @type {HTMLLIElement[]} */
    const branchRows = [];
    for (const br of visibleBranches) {
      const li = doc.createElement("li");
      li.className = "folder-activity-ref-item folder-activity-branch-item";
      li.setAttribute("data-branch-name", br.name);

      const main = doc.createElement("div");
      main.className = "folder-activity-ref-main";

      const lead = doc.createElement("div");
      lead.className = "folder-activity-ref-lead";
      lead.append(
        createRefChipElement(mb, doc, br.name, {
          label: br.name,
          kind: br.chip,
          ref: br.ref,
          current: br.current,
          menu: "inline",
        }),
      );

      if (br.isDefault) {
        const badge = doc.createElement("span");
        badge.className = "source-ref-selector-badge";
        badge.textContent = "default";
        lead.append(badge);
      } else if (br.checkedOut) {
        const badge = doc.createElement("span");
        badge.className = "source-ref-selector-badge";
        badge.textContent = "checked out";
        lead.append(badge);
      }
      if (br.current) {
        const badge = doc.createElement("span");
        badge.className = "source-ref-selector-badge";
        badge.textContent = "current";
        lead.append(badge);
      }

      const meta = doc.createElement("div");
      meta.className = "folder-activity-ref-meta";

      const shaLink = doc.createElement("a");
      shaLink.className = "folder-activity-ref-sha";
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
      meta.append(shaLink);

      if (br.updatedEpoch !== null) {
        meta.append(
          mb.ageLabel(br.updatedEpoch, {
            style: "relative",
            className: "folder-activity-ref-age",
            tip: exactTimestampTip(mb, br.updatedEpoch),
          }),
        );
      }

      main.append(lead, meta);
      li.append(main);
      if (br.pulls.length > 0) {
        li.append(buildBranchPullLine(br));
      }
      branchRows.push(li);
    }
    if (branchRows.length > 0) {
      branchesList.replaceChildren(...branchRows);
    } else {
      const emptyLi = doc.createElement("li");
      emptyLi.className = "folder-activity-refs-empty";
      emptyLi.textContent = "No branches found.";
      branchesList.replaceChildren(emptyLi);
    }

    if (branches.items.length > ACTIVITY_REFS_COLUMN_INITIAL_LIMIT) {
      const toggleBtn = doc.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn folder-activity-refs-show-all";
      toggleBtn.textContent = branchesShowAll
        ? "Show fewer branches"
        : `Show all ${mb.formatInteger(branches.items.length)} branches`;
      toggleBtn.addEventListener("click", () => {
        branchesShowAll = !branchesShowAll;
        repaint();
      });
      branchesColFooter.replaceChildren(toggleBtn);
      branchesColFooter.hidden = false;
    } else {
      branchesColFooter.replaceChildren();
      branchesColFooter.hidden = true;
    }

    // ── Right column: Tags ──
    tagsColHeading.innerHTML = headingTallyHtml(
      "Tags",
      tags.total > 0 ? mb.formatInteger(tags.total) : null,
    );
    const visibleTags = tagsShowAll
      ? tags.items
      : tags.items.slice(0, ACTIVITY_REFS_COLUMN_INITIAL_LIMIT);
    /** @type {HTMLLIElement[]} */
    const tagRows = [];
    for (const tag of visibleTags) {
      const li = doc.createElement("li");
      li.className = "folder-activity-ref-item folder-activity-tag-item";
      li.setAttribute("data-tag-name", tag.name);

      const main = doc.createElement("div");
      main.className = "folder-activity-ref-main";

      const lead = doc.createElement("div");
      lead.className = "folder-activity-ref-lead";
      lead.append(
        createRefChipElement(mb, doc, tag.name, {
          label: tag.name,
          kind: "tag",
          ref: tag.ref,
          current: tag.current,
          menu: "inline",
        }),
      );
      if (tag.current) {
        const badge = doc.createElement("span");
        badge.className = "source-ref-selector-badge";
        badge.textContent = "current";
        lead.append(badge);
      }

      const meta = doc.createElement("div");
      meta.className = "folder-activity-ref-meta";
      if (tag.commitHref && tag.shortOid) {
        const shaLink = doc.createElement("a");
        shaLink.className = "folder-activity-ref-sha";
        shaLink.setAttribute("href", tag.commitHref);
        const shaCode = doc.createElement("code");
        shaCode.className = "git-commit-sha";
        shaCode.textContent = tag.shortOid;
        shaLink.append(shaCode);
        shaLink.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (!isPlainPrimaryClick(mouse)) {
            return;
          }
          if (
            tag.commitHref &&
            typeof mb.navigation?.openRoute === "function" &&
            mb.navigation.openRoute(tag.commitHref)
          ) {
            mouse.preventDefault();
          }
        });
        meta.append(shaLink);
      }
      if (tag.updatedEpoch !== null) {
        meta.append(
          mb.ageLabel(tag.updatedEpoch, {
            style: "relative",
            className: "folder-activity-ref-age",
            tip: exactTimestampTip(mb, tag.updatedEpoch),
          }),
        );
      }

      main.append(lead, meta);
      li.append(main);
      tagRows.push(li);
    }
    if (tagRows.length > 0) {
      tagsList.replaceChildren(...tagRows);
    } else {
      const emptyLi = doc.createElement("li");
      emptyLi.className = "folder-activity-refs-empty";
      emptyLi.textContent = "No tags yet.";
      tagsList.replaceChildren(emptyLi);
    }

    if (tags.items.length > ACTIVITY_REFS_COLUMN_INITIAL_LIMIT) {
      const toggleBtn = doc.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn folder-activity-refs-show-all";
      toggleBtn.textContent = tagsShowAll
        ? "Show fewer tags"
        : `Show all ${mb.formatInteger(tags.items.length)} tags`;
      toggleBtn.addEventListener("click", () => {
        tagsShowAll = !tagsShowAll;
        repaint();
      });
      tagsColFooter.replaceChildren(toggleBtn);
      tagsColFooter.hidden = false;
    } else {
      tagsColFooter.replaceChildren();
      tagsColFooter.hidden = true;
    }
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

    // Update `mb.objects.mountList` reactive collection when rows, cached contributor
    // identities, freshness, emptyText, or error changed.
    const ghContributorsSnap = readGithubContributorsSnap();
    const nextFreshness = feed.loading
      ? "pending"
      : feed.error
        ? "error"
        : (updatesHandle?.freshness() ?? "current");
    const shouldNotify =
      feed.rows !== lastFeedRowsRef ||
      ghContributorsSnap !== lastFeedGhContributorsRef ||
      nextFreshness !== currentFeedFreshness ||
      feed.emptyText !== lastFeedEmptyText ||
      JSON.stringify(feed.error) !== JSON.stringify(lastFeedError);

    lastFeedRowsRef = feed.rows;
    lastFeedGhContributorsRef = ghContributorsSnap;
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
    const commitBarsSnap = commitBarsHandle?.get() ?? null;
    const updatesSnap = updatesHandle?.get() ?? null;
    const ghSnap = ghActivityHandle?.get() ?? null;
    const releasesSnap = releasesHandle?.get() ?? null;
    const ghContributorsSnap = readGithubContributorsSnap();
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
        cadenceMode,
      },
      {
        isGithub,
        isMirror,
        releasesSnapshot: releasesSnap,
        commitBarsSnapshot: commitBarsSnap,
        githubContributorsSnapshot: ghContributorsSnap,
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

    const releaseRevKey =
      releasesSnap &&
      typeof releasesSnap === "object" &&
      typeof (/** @type {Record<string, unknown>} */ (releasesSnap).revision) === "string" &&
      /** @type {string} */ (/** @type {Record<string, unknown>} */ (releasesSnap).revision)
        ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (releasesSnap).revision)
        : ghSnap &&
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
    paintReleases(desc.releases, releaseRevKey);
    paintRefsSection(desc.branches, desc.tags);
    paintFeedBand(desc.feed);

    if (scrollToReleasesPending && !releasesSection.hidden) {
      scrollToReleasesPending = false;
      if (typeof releasesSection.scrollIntoView === "function") {
        releasesSection.scrollIntoView({ block: "start" });
      }
    }
    if (scrollToRefsPending && !refsSection.hidden) {
      scrollToRefsPending = false;
      if (typeof refsSection.scrollIntoView === "function") {
        refsSection.scrollIntoView({ block: "start" });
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
    } else if (parsed.section === "refs") {
      refsExpanded = true;
      scrollToRefsPending = true;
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
  syncCommitBarsForPulse();
  syncBranchesForGhActivity();
  acquireUpdates();
  void loadRefs();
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
    unbindChartsControls();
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
    for (const cleanupChild of [...activeChildDisposers]) {
      cleanupChild();
    }
    activeChildDisposers.clear();
    feedListHandle?.dispose();
    feedListHandle = null;
    feedCollectionListeners.clear();
    unsubPulse();
    pulseHandle?.release();
    pulseHandle = null;
    releaseCommitBars();
    unsubUpdates();
    updatesHandle?.release();
    updatesHandle = null;
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityHandle = null;
    unsubMeta();
    metaHandle?.release();
    unsubReleases();
    releasesHandle?.release();
    releasesHandle = null;
    unsubGithubContributors();
    githubContributorsHandle?.release();
    githubContributorsHandle = null;
    if (
      mb.objects &&
      feedContributorsSnapshotByStore.get(mb.objects) === readGithubContributorsSnap
    ) {
      feedContributorsSnapshotByStore.delete(mb.objects);
    }
    releasesLoadingMore = false;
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
        if (commitBarsHandle) {
          jobs.push(commitBarsHandle.refresh().catch(() => undefined));
        }
        if (ghActivityHandle) {
          jobs.push(ghActivityHandle.refresh({ retry: true }).catch(() => undefined));
        }
        if (releasesHandle) {
          jobs.push(releasesHandle.refresh({ retry: true }).catch(() => undefined));
        }
        if (metaHandle) {
          jobs.push(metaHandle.refresh().catch(() => undefined));
        }
        jobs.push(loadRefs().catch(() => undefined));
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
