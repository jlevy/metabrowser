// Lazy-loaded `Pulse` (`L`) root folder view: 3-band repository telemetry, releases, and refs.
//
// Band 1: Pulse Summary (KPI strip, PR/Issue velocity bars, stacked per-commit add/del/merge
//         bars with PR & PR-stack brackets or `By period` cadence histogram, and 7-bar Mon–Sun
//         weekday chart).
// Band 2: Standalone collapsible Releases section (`data-section="pulse-releases"`, GitHub
//         releases ONLY, never plain Git tags) backed by cached paginated
//         `GET/POST /api/plugin/github/releases{-refresh}` with inline "Show all" / "Load more",
//         standalone `mb.refChip(..., { kind: "tag", menu: "inline" })`, and lazy KPress-sanitized
//         release notes.
// Band 3: Dedicated collapsible two-column Branches and Tags section (`data-section="pulse-refs"`,
//         `Branches | Tags`, 50/50 at >= 52rem, stacked narrow) populated for both local Git and
//         GitHub repos using standalone `mb.refChip(..., { menu: "inline" })` and
//         `source-ref-selector.js` row + line-2 linked-PR anatomy (zero ad-hoc buttons).
//
// Loads `pulse-tab.css` on demand (while sharing KPI/timeline widgets from `pulse.css`), routes
// `.view-header-end[data-counterpart]` to `view: "pulse"` while active, preserves avatar `<img>`
// nodes across repaints, and wires into the shell's single navigation Refresh (`refresh()`).

import {
  createFolderHealthReporter,
  createGitHubNoticePainter,
  describeFolderGitHubState,
  pickWorstFolderHealth,
  retryWith,
} from "./github-notice.js";
import {
  createPreservedActorState,
  exactTimestampTip,
  headingTallyHtml,
  patchPreservedActorIdentity,
} from "./pulse-digest-rows.js";
import { paintPulseKpiStrip } from "./pulse-kpi-strip.js";
import {
  describePulseView,
  extractActiveBranchNames,
  isPulseWindow,
  PULSE_CHURN_WINDOWS,
  PULSE_DEFAULT_WINDOW,
  PULSE_REFS_COLUMN_INITIAL_LIMIT,
  PULSE_RELEASES_PREVIEW_LIMIT,
  PULSE_WINDOWS,
  parsePulseFragment,
} from "./pulse-model.js";
import {
  canRequestCommitBars,
  describeBucketUnitPlural,
  paintTimelineBars,
  renderStackedCommitChart,
  renderTimelineAxis,
  renderTimelineCaption,
} from "./pulse-timeline-chart.js";

const FIRST_PAINT_WAIT_MS = 100;
// Bounds stylesheet wait in environments where `<link>` implements `sheet` without firing `load`.
const STYLESHEET_WAIT_CAP_MS = 250;
const PULL_MORE_TIP_LIMIT = 5;
let pulseInstanceSequence = 0;
let releaseNotesIdSequence = 0;

/** @type {WeakMap<Document, {promise: Promise<void>, link: Element | null}>} */
const loadedPulseSheets = new WeakMap();
/** @type {WeakSet<Document>} */
const settledPulseSheets = new WeakSet();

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
 * Load `pulse-tab.css` once per document without adding any bytes to startup or to folders
 * that never open the Pulse tab. When `options.nonBlocking` is true (T2 idle preload),
 * attaches with `media="print"` and flips to `"all"` on load so Overview paint is never blocked.
 * An interactive call (`nonBlocking !== true`) eagerly promotes any in-flight `media="print"`
 * link to `"all"`.
 *
 * @param {Document} doc
 * @param {{nonBlocking?: boolean}} [options]
 * @returns {Promise<void>}
 */
export function ensurePulseStyles(doc, options = {}) {
  const nonBlocking = options.nonBlocking === true;
  const cached = loadedPulseSheets.get(doc);
  if (cached) {
    if (!nonBlocking && cached.link) {
      activateStylesheetMedia(cached.link);
    }
    return cached.promise;
  }
  const href = new URL("./pulse-tab.css", import.meta.url).href;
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
      settledPulseSheets.add(doc);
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
          settledPulseSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedPulseSheets.get(doc)?.promise === pending) {
            loadedPulseSheets.delete(doc);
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
    settledPulseSheets.add(doc);
    pending = Promise.resolve();
  } else {
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    linkEl = link;
    if (!("sheet" in link)) {
      doc.head.append(link);
      settledPulseSheets.add(doc);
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
          settledPulseSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedPulseSheets.get(doc)?.promise === pending) {
            loadedPulseSheets.delete(doc);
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
    loadedPulseSheets.set(doc, { promise: pending, link: linkEl });
  }
  return pending;
}

const WARM_REFS_CACHE_MAX = 8;
/** @type {Map<string, readonly unknown[]>} */
const warmPulseRefsCache = new Map();
/** @type {Map<string, Promise<readonly unknown[] | null>>} */
const warmPulseRefsInFlight = new Map();
let pulseRefsPinListenerBound = false;
let pulseRefsCacheGeneration = 0;

function ensurePulseRefsPinInvalidation() {
  if (!pulseRefsPinListenerBound && typeof window !== "undefined" && window.addEventListener) {
    pulseRefsPinListenerBound = true;
    window.addEventListener("metabrowser:pin-changed", () => {
      clearPulseRefsCache();
    });
  }
}

/** Clear cached `/api/source/refs` entries held by Pulse. */
export function clearPulseRefsCache() {
  pulseRefsCacheGeneration += 1;
  warmPulseRefsCache.clear();
}

/**
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @returns {string}
 */
function pulseRefsRevision(mb) {
  const scopeRev = String(mb?.objects?.scope?.()?.revision ?? "");
  const ctxRev =
    typeof window !== "undefined"
      ? String(window.METABROWSER_REPOSITORY_CONTEXT?.revision ?? "")
      : "";
  return `${scopeRev}\0${ctxRev}`;
}

/**
 * Read cached `/api/source/refs` for *kind* from the shell's `source-ref-selector.js` cache
 * (populated in T1) or Pulse's own revision-scoped T2 cache.
 *
 * @param {"branch" | "tag"} kind
 * @param {string} revision
 * @returns {readonly unknown[] | null}
 */
function readWarmSourceRefs(kind, revision) {
  const selector =
    typeof window !== "undefined" ? /** @type {any} */ (window).MetabrowserSourceRefSelector : null;
  if (selector && typeof selector.readCachedRefs === "function") {
    try {
      // `source-ref-selector.js` already validates against its composite `currentRefsRevision()`
      // (`"${pin}\0${rev}\0${branch}"`) and returns `null` on miss/staleness.
      const cached = selector.readCachedRefs(kind);
      if (Array.isArray(cached)) {
        return cached;
      }
      if (cached && typeof cached === "object" && Array.isArray(cached.refs)) {
        return cached.refs;
      }
    } catch {
      // Ignore selector cache errors and fall back to local cache / network.
    }
  }
  const key = `${revision}\0${kind}`;
  return warmPulseRefsCache.get(key) ?? null;
}

/**
 * @param {string} revision
 * @param {"branch" | "tag"} kind
 * @param {readonly unknown[]} refs
 */
function storeWarmSourceRefs(revision, kind, refs) {
  const key = `${revision}\0${kind}`;
  warmPulseRefsCache.delete(key);
  warmPulseRefsCache.set(key, refs);
  while (warmPulseRefsCache.size > WARM_REFS_CACHE_MAX) {
    const oldest = warmPulseRefsCache.keys().next().value;
    if (oldest === undefined) {
      break;
    }
    warmPulseRefsCache.delete(oldest);
  }
}

/**
 * Warm `/api/source/refs?kind=branch` and `kind=tag` during T2 idle when `source-ref-selector.js`
 * has not already cached them, so opening `Pulse` renders Band 3 with zero post-click requests.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal, fetch?: typeof fetch}} [options]
 * @returns {Promise<void>}
 */
export async function prefetchPulseRefs(mb, options = {}) {
  ensurePulseRefsPinInvalidation();
  const selector =
    typeof window !== "undefined" ? /** @type {any} */ (window).MetabrowserSourceRefSelector : null;
  if (selector?.mounted?.()?.snapshot?.()?.open === true) {
    return;
  }
  if (selector && typeof selector.prefetchRefs === "function") {
    try {
      await selector.prefetchRefs(["branch", "tag"], options.signal);
      return;
    } catch {
      // Fall back to direct fetch below.
    }
  }
  const fetchFn = options.fetch ?? (typeof fetch === "function" ? fetch : null);
  if (typeof fetchFn !== "function" || options.signal?.aborted) {
    return;
  }
  const revision = pulseRefsRevision(mb);
  const startedGen = pulseRefsCacheGeneration;
  /** @param {"branch" | "tag"} kind */
  const warmKind = (kind) => {
    if (readWarmSourceRefs(kind, revision) !== null) {
      return Promise.resolve(null);
    }
    const key = `${revision}\0${kind}`;
    const existing = warmPulseRefsInFlight.get(key);
    if (existing) {
      return existing;
    }
    const job = Promise.resolve(
      fetchFn(`/api/source/refs?kind=${kind}`, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: options.signal,
      }),
    )
      .then(async (res) => {
        if (!res.ok || options.signal?.aborted) {
          return null;
        }
        const body = await res.json();
        if (options.signal?.aborted || startedGen !== pulseRefsCacheGeneration) {
          return null;
        }
        const refs = body && typeof body === "object" && Array.isArray(body.refs) ? body.refs : [];
        storeWarmSourceRefs(revision, kind, refs);
        return refs;
      })
      .catch(() => null)
      .finally(() => {
        if (warmPulseRefsInFlight.get(key) === job) {
          warmPulseRefsInFlight.delete(key);
        }
      });
    warmPulseRefsInFlight.set(key, job);
    return job;
  };
  await Promise.all([warmKind("branch"), warmKind("tag")]);
}

/** @type {MetabrowserGithubPullStateIcon | null} */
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

/**
 * A count as the reader is shown it: a lower bound, "5+", when only part of its list is held.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {number} count
 * @param {boolean} partial
 */
function countFigure(mb, count, partial) {
  return `${mb.formatInteger(count)}${partial ? "+" : ""}`;
}

/** @typedef {Readonly<{figure: string, word: string}>} WindowCount */

/**
 * What a list did in the window. A zero from a part of the list says nothing, so it is left
 * out, and none may be left.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {ReadonlyArray<{count: number, word: string}>} counts
 * @param {boolean} partial
 * @returns {WindowCount[]}
 */
function windowCounts(mb, counts, partial) {
  return counts
    .filter(({ count }) => count > 0 || !partial)
    .map(({ count, word }) => ({ figure: countFigure(mb, count, partial), word }));
}

/**
 * *counts* as one line, "5 merged · 6 opened".
 *
 * @param {readonly WindowCount[]} counts
 * @returns {MetabrowserCountParts}
 */
function countsLine(counts) {
  return counts.flatMap(({ figure, word }, index) => [
    ...(index > 0 ? [" ", { separator: "·", spoken: ", " }, " "] : []),
    { number: figure },
    ` ${word}`,
  ]);
}

/** @param {readonly WindowCount[]} counts */
function spokenCounts(counts) {
  return counts.map(({ figure, word }) => `${figure} ${word}`).join(", ");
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
 * Switch to a main navigation tab (`git`, `pulls`, or `issues`) or open an internal route cleanly.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {"git" | "pulls" | "issues"} tabId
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
 * Render and mount the `Pulse` (`L`) root folder view into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   isGithub?: boolean,
 *   pagePath?: string,
 *   fetch?: typeof fetch,
 * }} [options]
 * @returns {Promise<Readonly<{ready: Promise<void>, refresh: () => Promise<boolean>, suspend: () => void, resume: () => void, dispose: () => void}>>}
 */
export async function renderPulseView(container, _ctx, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  const stylesReady = ensurePulseStyles(doc);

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

  /** @returns {import("./pulse-model.js").ParsedPulseFragment} */
  const readCurrentFragment = () => {
    const navFrag = mb.navigation?.current?.()?.fragment;
    const parsedNav = parsePulseFragment(navFrag);
    if (parsedNav.matched) {
      return parsedNav;
    }
    const hashFrag = typeof location !== "undefined" ? location.hash : "";
    return parsePulseFragment(hashFrag);
  };

  const initialFragment = readCurrentFragment();

  // ── View state ────────────────────────────────────────────────────────
  /** @type {import("./pulse-model.js").PulseWindow} */
  let activeWindow = PULSE_DEFAULT_WINDOW;
  /** @type {import("./pulse-model.js").PulseScope} */
  let activeScope = "default";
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
  root.className = "folder-pulse";

  // Toolbar
  const filterControls = mb.filterControls;
  const toolbar = doc.createElement("div");
  toolbar.className = "folder-pulse-toolbar";

  const choicesWrap = doc.createElement("div");
  choicesWrap.className = "folder-pulse-toolbar-group folder-pulse-choice-groups";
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
          key: "pulse-window",
          select: "one",
          layout: "joined",
          label: "Time window",
          options: PULSE_WINDOWS.map((w) => ({ value: w.id, label: w.label })),
          value: activeWindow,
        }) +
        filterControls.groupHtml({
          key: "pulse-scope",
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

  const freshnessEl = doc.createElement("span");
  freshnessEl.className = "folder-pulse-freshness";
  freshnessEl.hidden = true;

  const toolbarEnd = doc.createElement("div");
  toolbarEnd.className = "folder-pulse-toolbar-end";
  toolbarEnd.append(freshnessEl);

  toolbar.append(choicesWrap, toolbarEnd);

  const unbindToolbarControls = filterControls
    ? filterControls.bind(toolbar, {
        onChange(key, value, select) {
          if (select !== "one") {
            return;
          }
          if (key === "pulse-window" && isPulseWindow(value)) {
            if (activeWindow === value) {
              return;
            }
            activeWindow = value;
            cadenceMode = "auto";
            acquirePulse();
            syncCommitBarsForPulse();
            if (ghActivityHandle) {
              acquireGhActivity();
            } else {
              syncBranchesForGhActivity();
            }
            repaint();
          } else if (key === "pulse-scope" && (value === "default" || value === "all")) {
            if (activeScope === value) {
              return;
            }
            activeScope = value;
            cadenceMode = "auto";
            acquirePulse();
            syncCommitBarsForPulse();
            repaint();
          }
        },
      })
    : () => {};

  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "folder-pulse-notice-slot";
  noticeSlot.hidden = true;

  const stateSlot = doc.createElement("div");
  stateSlot.className = "folder-pulse-state-slot";
  stateSlot.hidden = true;

  const contentEl = doc.createElement("div");
  contentEl.className = "folder-pulse-content";
  contentEl.hidden = true;

  // Band 1: Pulse Summary
  const summaryBand = doc.createElement("section");
  summaryBand.className = "folder-pulse-band folder-pulse-summary";
  summaryBand.setAttribute("aria-label", "Repository pulse summary");
  const kpiGrid = doc.createElement("div");
  kpiGrid.className = "folder-pulse-kpi-grid";
  const velocityWrap = doc.createElement("div");
  velocityWrap.className = "folder-pulse-velocity-bars";
  velocityWrap.hidden = true;
  const chartsGrid = doc.createElement("div");
  chartsGrid.className = "folder-pulse-charts-grid";
  const unbindChartsControls = filterControls
    ? filterControls.bind(chartsGrid, {
        onChange(key, value, select) {
          if (select !== "one" || key !== "pulse-cadence-mode") {
            return;
          }
          if (value === "commits") {
            cadenceMode = "commits";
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
  const instanceId = `folder-pulse-${++pulseInstanceSequence}`;
  const releasesSection = doc.createElement("section");
  releasesSection.className = "folder-pulse-band folder-pulse-section folder-pulse-releases";
  releasesSection.setAttribute("data-section", "pulse-releases");
  const releasesToggleId = `${instanceId}-releases-toggle`;
  const releasesBodyId = `${instanceId}-releases-body`;
  releasesSection.setAttribute("aria-labelledby", releasesToggleId);
  const releasesHeading = doc.createElement("h2");
  releasesHeading.className = "section-heading folder-pulse-section-heading";
  const releasesToggle = doc.createElement("button");
  releasesToggle.type = "button";
  releasesToggle.id = releasesToggleId;
  releasesToggle.className =
    "section-disclosure-trigger disclosure-toggle folder-pulse-section-toggle";
  releasesToggle.setAttribute("aria-expanded", "true");
  releasesToggle.setAttribute("aria-controls", releasesBodyId);
  releasesToggle.addEventListener("click", () => {
    releasesExpanded = !releasesExpanded;
    repaint();
  });
  releasesHeading.append(releasesToggle);
  const releasesBody = doc.createElement("div");
  releasesBody.id = releasesBodyId;
  releasesBody.className = "folder-pulse-section-body";
  const releasesList = doc.createElement("ul");
  releasesList.className = "folder-pulse-releases-list";
  const releasesFooter = doc.createElement("div");
  releasesFooter.className = "folder-pulse-releases-footer";
  releasesFooter.hidden = true;
  const releasesFooterMeta = doc.createElement("div");
  releasesFooterMeta.className = "folder-pulse-releases-footer-meta";
  const releasesSentinelHost = doc.createElement("div");
  releasesSentinelHost.className = "folder-pulse-releases-sentinel";
  releasesFooter.append(releasesFooterMeta, releasesSentinelHost);
  releasesBody.append(releasesList, releasesFooter);

  let releasesCanLoadMore = false;
  /** @type {string | null} */
  let releasesLoadMoreError = null;
  const releasesSentinel = mb.mountInfiniteScrollSentinel(releasesSentinelHost, {
    label: "Loading more releases",
    canLoadMore: () => releasesCanLoadMore,
    isLoading: () => releasesLoadingMore,
    hasError: () => releasesLoadMoreError !== null,
    errorMessage: () => releasesLoadMoreError ?? "Could not read the next page.",
    onLoadMore: () => loadNextReleasesPage(),
    onRetry: () => loadNextReleasesPage(),
    doc,
  });
  releasesSection.append(releasesHeading, releasesBody);

  // Band 3: Dedicated Two-Column Branches and Tags Section (Branches | Tags)
  const refsSection = doc.createElement("section");
  refsSection.className = "folder-pulse-band folder-pulse-section folder-pulse-refs";
  refsSection.setAttribute("data-section", "pulse-refs");
  const refsToggleId = `${instanceId}-refs-toggle`;
  const refsBodyId = `${instanceId}-refs-body`;
  refsSection.setAttribute("aria-labelledby", refsToggleId);
  const refsHeading = doc.createElement("h2");
  refsHeading.className = "section-heading folder-pulse-section-heading";
  const refsToggle = doc.createElement("button");
  refsToggle.type = "button";
  refsToggle.id = refsToggleId;
  refsToggle.className = "section-disclosure-trigger disclosure-toggle folder-pulse-section-toggle";
  refsToggle.setAttribute("aria-expanded", "true");
  refsToggle.setAttribute("aria-controls", refsBodyId);
  refsToggle.addEventListener("click", () => {
    refsExpanded = !refsExpanded;
    repaint();
  });
  refsHeading.append(refsToggle);
  const refsBody = doc.createElement("div");
  refsBody.id = refsBodyId;
  refsBody.className = "folder-pulse-section-body";

  const refsGrid = doc.createElement("div");
  refsGrid.className = "folder-pulse-refs-grid";

  const branchesCol = doc.createElement("div");
  branchesCol.className = "folder-pulse-refs-col folder-pulse-refs-branches";
  branchesCol.setAttribute("data-refs-column", "branches");
  const branchesColHeading = doc.createElement("h3");
  branchesColHeading.className = "section-heading folder-pulse-refs-col-heading";
  const branchesList = doc.createElement("ul");
  branchesList.className = "folder-pulse-refs-list folder-pulse-branches-list";
  const branchesColFooter = doc.createElement("div");
  branchesColFooter.className = "folder-pulse-refs-col-footer";
  branchesColFooter.hidden = true;
  branchesCol.append(branchesColHeading, branchesList, branchesColFooter);

  const tagsCol = doc.createElement("div");
  tagsCol.className = "folder-pulse-refs-col folder-pulse-refs-tags";
  tagsCol.setAttribute("data-refs-column", "tags");
  const tagsColHeading = doc.createElement("h3");
  tagsColHeading.className = "section-heading folder-pulse-refs-col-heading";
  const tagsList = doc.createElement("ul");
  tagsList.className = "folder-pulse-refs-list folder-pulse-tags-list";
  const tagsColFooter = doc.createElement("div");
  tagsColFooter.className = "folder-pulse-refs-col-footer";
  tagsColFooter.hidden = true;
  tagsCol.append(tagsColHeading, tagsList, tagsColFooter);

  refsGrid.append(branchesCol, tagsCol);
  refsBody.append(refsGrid);
  refsSection.append(refsHeading, refsBody);

  contentEl.append(summaryBand, releasesSection, refsSection);
  root.append(toolbar, noticeSlot, stateSlot, contentEl);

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
  let ghActivityHandle = null;
  /** @type {() => void} */
  let unsubGhActivity = () => {};
  let ghActivityKey = "";
  /** @type {readonly string[]} */
  let trackedBranches = Object.freeze([]);
  let trackedBranchesSig = "";

  /** @type {MetabrowserProjectionHandle | null} */
  const metaHandle = isGithub ? mb.objects.projection({ name: "repo-metadata" }) : null;
  const unsubMeta = metaHandle ? metaHandle.subscribe(() => repaint()) : () => {};

  /** @type {MetabrowserProjectionHandle | null} */
  let releasesHandle = null;
  if (isGithub) {
    try {
      releasesHandle = mb.objects.projection({ name: "github-releases" });
    } catch {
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

  const healthReporter = createFolderHealthReporter(mb, "folder.pulse");
  const paintNotice = createGitHubNoticePainter(
    noticeSlot,
    "notice folder-pulse-notice",
    mb.savedGitHubData,
  );
  let lastStatusSig = "";
  let lastFreshnessSig = "";
  let lastSummarySig = "";
  let lastReleasesFooterSig = "";
  let lastRefsSig = "";

  // ── Projection acquisition helpers ────────────────────────────────────
  function acquirePulse() {
    const params = {
      window: activeWindow,
      scope: activeScope,
      include_churn: PULSE_CHURN_WINDOWS.has(activeWindow) ? "1" : "0",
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
    unsubGhActivity = ghActivityHandle.subscribe(() => repaint());
  }

  function syncBranchesForGhActivity() {
    if (!isGithub || disposed) {
      return;
    }
    const pulseSnap = pulseHandle?.get() ?? null;
    const pulseFresh = pulseHandle?.freshness() ?? "absent";
    if (!pulseSnap) {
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

  /** @param {{bypassCache?: boolean}} [loadOpts] */
  async function loadRefs(loadOpts = {}) {
    if (disposed || pinChangedEventSeen) {
      return;
    }
    const bypassCache = loadOpts.bypassCache === true;
    const revision = pulseRefsRevision(mb);
    const cachedBranches = bypassCache ? null : readWarmSourceRefs("branch", revision);
    const cachedTags = bypassCache ? null : readWarmSourceRefs("tag", revision);
    if (cachedBranches !== null || cachedTags !== null) {
      refsSnapshot = {
        branches: cachedBranches ?? refsSnapshot.branches,
        tags: cachedTags ?? refsSnapshot.tags,
      };
      if (cachedBranches !== null && cachedTags !== null) {
        repaint();
        return;
      }
    }
    refsController?.abort();
    const controller = new AbortController();
    refsController = controller;
    const startedGen = pulseRefsCacheGeneration;

    /** @param {"branch" | "tag"} kind */
    const readKind = async (kind) => {
      if (!bypassCache) {
        const hit = readWarmSourceRefs(kind, revision);
        if (hit !== null) {
          return hit;
        }
      }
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
        const refs = body && typeof body === "object" && Array.isArray(body.refs) ? body.refs : [];
        if (startedGen === pulseRefsCacheGeneration && options.fetch === undefined) {
          storeWarmSourceRefs(revision, kind, refs);
        }
        return refs;
      } catch {
        return null;
      }
    };

    const [branches, tags] = await Promise.all([
      cachedBranches !== null ? Promise.resolve(cachedBranches) : readKind("branch"),
      cachedTags !== null ? Promise.resolve(cachedTags) : readKind("tag"),
    ]);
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
    releasesLoadMoreError = null;
    repaint();
    try {
      if (nextAfter) {
        await releasesHandle.refresh({ after: nextAfter });
      } else {
        await releasesHandle.refresh({ retry: true });
      }
    } catch {
      if (!disposed) {
        releasesLoadMoreError = "Could not read the next page.";
      }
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
   * @param {import("./pulse-model.js").PulseReleaseItem} rel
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

  // ── Painters ──────────────────────────────────────────────────────────
  /** @param {import("./pulse-model.js").PulseViewDescription["freshness"]} freshness */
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
      className: "folder-pulse-freshness-age",
      tip: exactTimestampTip(mb, freshness.updatedEpoch),
    });
    freshnessEl.replaceChildren(doc.createTextNode("Updated "), age);
    freshnessEl.hidden = false;
  }

  /** @param {import("./pulse-model.js").PulseViewDescription} desc */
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
        className: `folder-pulse-kpi-${cfg.key}`,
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
    const pullFlow = summary.pulls.available
      ? windowCounts(
          mb,
          [
            { count: summary.pulls.merged, word: "merged" },
            { count: summary.pulls.opened, word: "opened" },
            ...(summary.pulls.closed > 0 ? [{ count: summary.pulls.closed, word: "closed" }] : []),
          ],
          summary.pulls.limited,
        )
      : [];
    if (summary.pulls.show) {
      const open = [{ figure: mb.formatInteger(summary.pulls.openTotal ?? 0), word: "open" }];
      const health = [
        { count: summary.pulls.openReady, word: "ready" },
        { count: summary.pulls.openFailing, word: "failing" },
      ]
        .filter(({ count }) => count > 0)
        .map(({ count, word }) => ({ figure: mb.formatInteger(count), word }));
      const known = pullFlow.length > 0;
      addKpi({
        key: "pulls",
        label: "Pulls",
        primaryNodes: mb.countPartsNodes(countsLine(known ? pullFlow : open)),
        secondaryNodes: mb.countPartsNodes(countsLine(known ? [...open, ...health] : health)),
        href: summary.pulls.href,
        onClick: () => openMainSurface(mb, "pulls", summary.pulls.href, doc),
      });
    }

    // 4. Issues KPI (GitHub)
    const issueFlow =
      summary.issues.opened > 0 || summary.issues.closed > 0
        ? windowCounts(
            mb,
            [
              { count: summary.issues.opened, word: "opened" },
              { count: summary.issues.closed, word: "closed" },
            ],
            summary.issues.limited,
          )
        : [];
    if (summary.issues.show) {
      addKpi({
        key: "issues",
        label: "Issues",
        primaryNodes: mb.countPartsNodes(
          countsLine(
            summary.issues.openTotal !== null
              ? [{ figure: mb.formatInteger(summary.issues.openTotal), word: "open" }]
              : issueFlow.slice(0, 1),
          ),
        ),
        secondaryNodes: mb.countPartsNodes(countsLine(issueFlow)),
        href: summary.issues.href,
        external: false,
        onClick: () => openMainSurface(mb, "issues", summary.issues.href, doc),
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
        href: "/view/#pulse-releases",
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
      href: "/view/#pulse-refs",
      onClick: () => {
        refsExpanded = true;
        repaint();
        if (typeof refsSection.scrollIntoView === "function") {
          refsSection.scrollIntoView({ block: "start" });
        }
      },
    });

    // 7. Net Default-Branch Churn KPI (strictly when window <= 90d)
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
      } else if (summary.churn.indexing) {
        addKpi({
          key: "churn",
          label: "Net Churn",
          primaryNodes: [mb.createLoadingProgress("missing", "Indexing net churn", doc)],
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
      itemClassName: "folder-pulse-kpi",
      ariaLabel: "Repository pulse key metrics",
    });

    // Proportional horizontal CSS velocity bars (zero Chart.js)
    /** @type {HTMLElement[]} */
    const velRows = [];
    if (summary.pulls.show && summary.pulls.bars.total > 0) {
      const row = doc.createElement("div");
      row.className = "folder-pulse-velocity-row";
      const label = doc.createElement("span");
      label.className = "folder-pulse-velocity-label";
      label.textContent = "PR velocity";
      const track = doc.createElement("div");
      track.className = "folder-pulse-velocity-track";
      track.setAttribute("role", "img");
      track.setAttribute("aria-label", `Pull requests: ${spokenCounts(pullFlow)}`);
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
        span.className = `folder-pulse-velocity-seg folder-pulse-velocity-seg-${seg.cls}`;
        span.style.setProperty("--seg-width", `${Math.max(4, seg.pct)}%`);
        span.setAttribute(
          "data-tip-text",
          `${seg.name}: ${countFigure(mb, seg.count, summary.pulls.limited)}`,
        );
        track.append(span);
      }
      const legend = doc.createElement("span");
      legend.className = "folder-pulse-velocity-legend";
      legend.append(...mb.countPartsNodes(countsLine(pullFlow)));
      row.append(label, track, legend);
      velRows.push(row);
    }

    if (summary.issues.show && summary.issues.bars.total > 0) {
      const row = doc.createElement("div");
      row.className = "folder-pulse-velocity-row";
      const label = doc.createElement("span");
      label.className = "folder-pulse-velocity-label";
      label.textContent = "Issue velocity";
      const track = doc.createElement("div");
      track.className = "folder-pulse-velocity-track";
      track.setAttribute("role", "img");
      track.setAttribute("aria-label", `Issues: ${spokenCounts(issueFlow)}`);
      if (summary.issues.opened > 0) {
        const span = doc.createElement("span");
        span.className = "folder-pulse-velocity-seg folder-pulse-velocity-seg-opened";
        span.style.setProperty("--seg-width", `${Math.max(4, summary.issues.bars.openedPct)}%`);
        span.setAttribute(
          "data-tip-text",
          `Opened: ${countFigure(mb, summary.issues.opened, summary.issues.limited)}`,
        );
        track.append(span);
      }
      if (summary.issues.closed > 0) {
        const span = doc.createElement("span");
        span.className = "folder-pulse-velocity-seg folder-pulse-velocity-seg-merged";
        span.style.setProperty("--seg-width", `${Math.max(4, summary.issues.bars.closedPct)}%`);
        span.setAttribute(
          "data-tip-text",
          `Closed: ${countFigure(mb, summary.issues.closed, summary.issues.limited)}`,
        );
        track.append(span);
      }
      const legend = doc.createElement("span");
      legend.className = "folder-pulse-velocity-legend";
      legend.append(
        ...mb.countPartsNodes([
          ...countsLine(issueFlow),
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

    // Charts row: Stacked Commit Bars / Commit Cadence Histogram + 7-bar Mon–Sun Weekday Chart
    const cadenceCard = doc.createElement("div");
    cadenceCard.className = "folder-pulse-chart-card folder-pulse-cadence-card";
    const cadenceHead = doc.createElement("div");
    cadenceHead.className = "folder-pulse-chart-head";
    const cadenceTitle = doc.createElement("h2");
    cadenceTitle.className = "section-heading folder-pulse-chart-heading";
    cadenceTitle.innerHTML = headingTallyHtml(
      "Commit Cadence",
      summary.cadence.totalCommits > 0 ? mb.formatInteger(summary.cadence.totalCommits) : null,
    );
    cadenceHead.append(cadenceTitle);

    const showingStackedCommits = summary.cadenceMode === "commits" && summary.commitBars.available;
    if (summary.commitBars.available && filterControls) {
      const controlsWrap = doc.createElement("div");
      controlsWrap.className = "folder-pulse-chart-controls";
      controlsWrap.innerHTML = filterControls.groupHtml({
        key: "pulse-cadence-mode",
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
    }
    cadenceCard.append(cadenceHead);

    if (showingStackedCommits) {
      cadenceCard.append(
        renderStackedCommitChart(doc, summary.commitBars, {
          compact: false,
          mb,
          className: "folder-pulse-timeline",
          chartClassName: "folder-pulse-commit-bars",
          captionClassName: "folder-pulse-cadence-caption",
          axisClassName: "folder-pulse-axis-labels",
        }),
      );
    } else {
      cadenceCard.append(
        renderTimelineCaption(doc, summary.cadence.caption, {
          className: "folder-pulse-cadence-caption",
        }),
      );

      if (summary.cadence.buckets.length > 0) {
        const timelineWrap = doc.createElement("div");
        timelineWrap.className = "pulse-timeline folder-pulse-timeline";
        timelineWrap.setAttribute("data-timeline-mode", "bucketed");

        const chart = doc.createElement("div");
        chart.className = "folder-pulse-cadence-chart";
        chart.style.setProperty("--cadence-buckets", String(summary.cadence.buckets.length));
        chart.setAttribute("role", "img");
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
          slotClass: "folder-pulse-cadence-slot",
          barClass: "folder-pulse-bar",
          activeBarClass: "folder-pulse-bar-active",
          zeroBarClass: "folder-pulse-bar-zero",
        });
        const axis = renderTimelineAxis(doc, summary.cadence.ticks, {
          className: "folder-pulse-axis-labels",
        });
        timelineWrap.append(chart, axis);
        cadenceCard.append(timelineWrap);
      }
    }

    const weekdayCard = doc.createElement("div");
    weekdayCard.className = "folder-pulse-chart-card folder-pulse-weekday-card";
    const weekdayHead = doc.createElement("div");
    weekdayHead.className = "folder-pulse-chart-head";
    const weekdayTitle = doc.createElement("h2");
    weekdayTitle.className = "section-heading folder-pulse-chart-heading";
    weekdayTitle.textContent = "By Weekday";
    weekdayHead.append(weekdayTitle);
    weekdayCard.append(
      weekdayHead,
      renderTimelineCaption(doc, summary.weekdays.caption, {
        className: "folder-pulse-weekday-caption",
      }),
    );

    if (summary.weekdays.pending) {
      const pending = mb.createLoadingProgress("missing", "Loading weekday distribution");
      pending.classList.add("folder-pulse-weekday-pending");
      weekdayCard.append(pending);
    } else {
      const wChart = doc.createElement("div");
      wChart.className = "folder-pulse-weekday-chart";
      wChart.setAttribute("role", "img");
      wChart.setAttribute("aria-label", "Commits by day of week, Monday through Sunday");
      for (const day of summary.weekdays.days) {
        const col = doc.createElement("div");
        col.className = "folder-pulse-weekday-col";
        col.setAttribute("data-weekday", day.label);
        col.setAttribute("data-tip-text", day.tooltip);
        const slot = doc.createElement("span");
        slot.className = "folder-pulse-weekday-slot";
        const bar = doc.createElement("span");
        bar.className =
          day.commits > 0
            ? "folder-pulse-bar folder-pulse-bar-active"
            : "folder-pulse-bar folder-pulse-bar-zero";
        bar.style.setProperty("--bar-height", `${day.heightPct}%`);
        slot.append(bar);
        const lbl = doc.createElement("span");
        lbl.className = "folder-pulse-weekday-label";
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
   * Git tags), preserving release actor avatar `<img>` DOM nodes across repaints.
   *
   * @param {import("./pulse-model.js").PulseViewDescription["releases"]} releases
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
      releasesCanLoadMore = false;
      releasesFooter.hidden = true;
      releasesFooterMeta.replaceChildren();
      releasesSentinel.sync();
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
      : releases.items.slice(0, PULSE_RELEASES_PREVIEW_LIMIT);

    /** @type {Set<string>} */
    const activeIds = new Set();
    /** @type {HTMLLIElement[]} */
    const ordered = [];

    for (const rel of visibleItems) {
      activeIds.add(rel.id);
      let cached = releaseDomCache.get(rel.id);
      if (!cached) {
        const li = doc.createElement("li");
        li.className = "folder-pulse-release-item";
        li.setAttribute("data-release-id", rel.id);

        const row = doc.createElement("div");
        row.className = "folder-pulse-release-row";

        const lead = doc.createElement("div");
        lead.className = "folder-pulse-release-lead";

        const actorWrap = doc.createElement("span");
        actorWrap.className = "folder-pulse-release-actor";

        const actions = doc.createElement("div");
        actions.className = "folder-pulse-release-actions";

        row.append(lead, actorWrap, actions);

        const notesHost = doc.createElement("div");
        notesHost.id = `${instanceId}-release-notes-${++releaseNotesIdSequence}`;
        // GitHub release notes are chrome prose, so they read in sans even under the serif
        // reading font (docs/design-system.md, "Serif Is for Documents").
        notesHost.className = "folder-pulse-release-notes chrome-prose";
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

      const hasActor = rel.actor
        ? patchPreservedActorIdentity(mb, doc, cached.actorWrap, cached.actorState, rel.actor, {
            className: "folder-pulse-actor",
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
            titleSpan.className = "folder-pulse-release-title";
            titleSpan.textContent = rel.title;
            leadNodes.push(titleSpan);
          }

          /** @param {string} label @param {string} className */
          const makeReleaseBadge = (label, className) =>
            typeof mb.statusBadge === "function"
              ? mb.statusBadge(label, { className, doc })
              : (() => {
                  const el = doc.createElement("span");
                  el.className = `file-header-badge ${className}`;
                  el.textContent = label;
                  return el;
                })();
          if (rel.isLatest) {
            leadNodes.push(makeReleaseBadge("Latest", "folder-pulse-badge-success"));
          } else if (rel.isDraft) {
            leadNodes.push(makeReleaseBadge("Draft", "folder-pulse-badge-neutral"));
          } else if (rel.isPrerelease) {
            leadNodes.push(makeReleaseBadge("Pre-release", "folder-pulse-badge-warning"));
          }
          lead.replaceChildren(...leadNodes);

          /** @type {Node[]} */
          const actionNodes = [];
          if (rel.hasNotes) {
            const notesBtn = doc.createElement("button");
            notesBtn.type = "button";
            notesBtn.className =
              "section-disclosure-trigger disclosure-toggle folder-pulse-release-notes-toggle";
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
            extLink.className = "folder-pulse-action-link";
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
                className: "folder-pulse-release-age",
                tip: exactTimestampTip(mb, rel.publishedEpoch),
              }),
            );
          }
          actions.replaceChildren(...actionNodes);
        }
      }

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
            kpressHost.className = "metabrowser-kpress-host folder-pulse-release-prose";
            kpressHost.append(article);
            /** @type {Node[]} */
            const bodyNodes = [kpressHost];
            if (noteState.truncated) {
              const trunc = doc.createElement("p");
              trunc.className = "folder-pulse-release-trunc";
              trunc.textContent = "Release notes truncated.";
              bodyNodes.push(trunc);
            }
            cached.notesHost.replaceChildren(...bodyNodes);
          } else if (rel.notesExcerpt) {
            const p = doc.createElement("p");
            p.className = "folder-pulse-release-excerpt";
            p.textContent = rel.notesExcerpt;
            cached.notesHost.replaceChildren(p);
          } else {
            const p = doc.createElement("p");
            p.className = "folder-pulse-release-excerpt";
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

    // Inline "Show all" expansion toggle + automatic scroll-driven pagination once expanded.
    const hiddenPreviewCount = releases.items.length - visibleItems.length;
    const atCacheCap = releases.backing === "releases" && releases.truncated && !releases.hasMore;
    const needsShowAll =
      !releasesShowAll &&
      (hiddenPreviewCount > 0 || releases.hasMore || (!releases.complete && !atCacheCap));
    const needsLoadMore =
      releasesShowAll &&
      !atCacheCap &&
      (releases.hasMore || (!releases.complete && releasesHandle !== null && !releases.refreshing));
    releasesCanLoadMore = needsLoadMore;
    const showCapCaption = atCacheCap && !needsShowAll;
    const showFooter =
      needsShowAll ||
      needsLoadMore ||
      showCapCaption ||
      releases.refreshing ||
      releasesLoadingMore ||
      releasesLoadMoreError !== null;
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
      releasesLoadMoreError,
    ]);
    if (footerSig !== lastReleasesFooterSig) {
      lastReleasesFooterSig = footerSig;
      if (!showFooter) {
        releasesFooter.hidden = true;
        releasesFooterMeta.replaceChildren();
      } else {
        /** @type {Node[]} */
        const footerNodes = [];
        if (showCapCaption && !releases.refreshing) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-pulse-releases-count";
          const word = visibleItems.length === 1 ? "release" : "releases";
          countSpan.textContent = `Showing the latest ${mb.formatInteger(visibleItems.length)} ${word}`;
          footerNodes.push(countSpan);
        } else if (releases.totalCount !== null && releases.totalCount > visibleItems.length) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-pulse-releases-count";
          countSpan.textContent = `Showing ${mb.formatInteger(visibleItems.length)} of ${mb.formatInteger(releases.totalCount)} releases`;
          footerNodes.push(countSpan);
        } else if (!releases.refreshing) {
          const countSpan = doc.createElement("span");
          countSpan.className = "folder-pulse-releases-count";
          countSpan.textContent = `Showing ${mb.formatInteger(visibleItems.length)} releases`;
          footerNodes.push(countSpan);
        }

        if (releases.refreshing) {
          footerNodes.push(mb.createLoadingProgress("updating", "Loading full release history"));
        }

        if (needsShowAll) {
          const showAllBtn = doc.createElement("button");
          showAllBtn.type = "button";
          showAllBtn.className = "btn folder-pulse-releases-show-all";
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
        }

        releasesFooterMeta.replaceChildren(...footerNodes);
        releasesFooter.hidden = false;
      }
    }
    releasesSentinel.sync();
  }

  /**
   * @param {import("./pulse-model.js").PulseBranchItem} br
   * @returns {HTMLAnchorElement}
   */
  function buildBranchPullLine(br) {
    const [first] = br.pulls;
    const others = Math.max(0, br.pullsTotal - 1);
    const link = doc.createElement("a");
    link.className = "folder-pulse-ref-pull";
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
    iconSlot.className = "folder-pulse-ref-pull-icon";
    iconSlot.setAttribute("data-pull-state", first.state);
    if (loadedPullStateIcon) {
      iconSlot.append(loadedPullStateIcon(first.state, { named: true }));
    } else {
      iconSlot.setAttribute("aria-hidden", "true");
      iconSlot.innerHTML = mb.pulseGlyph("pull");
    }

    const titleSpan = doc.createElement("span");
    titleSpan.className = "folder-pulse-ref-pull-title";
    titleSpan.append(...renderPullTitleNodes(mb, doc, first.title));

    const numSpan = doc.createElement("span");
    numSpan.className = "source-ref-selector-pull-number folder-pulse-ref-pull-number";
    numSpan.textContent = `#${mb.formatInteger(first.number)}`;

    link.append(iconSlot, titleSpan, numSpan);
    if (others > 0) {
      const moreSpan = doc.createElement("span");
      moreSpan.className = "folder-pulse-ref-pull-more";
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
   * `@container pulse-pane >= 52rem`, stacked narrow) using standalone `mb.refChip(..., {
   * menu: "inline" })`, `.source-ref-selector-badge`, right-aligned `.git-commit-sha` and
   * `mb.ageLabel`, and `source-ref-selector.js`'s line-2 linked PR anatomy.
   *
   * @param {import("./pulse-model.js").PulseViewDescription["branches"]} branches
   * @param {import("./pulse-model.js").PulseViewDescription["tags"]} tags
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
      : branches.items.slice(0, PULSE_REFS_COLUMN_INITIAL_LIMIT);
    /** @type {HTMLLIElement[]} */
    const branchRows = [];
    for (const br of visibleBranches) {
      const li = doc.createElement("li");
      li.className = "folder-pulse-ref-item folder-pulse-branch-item";
      li.setAttribute("data-branch-name", br.name);

      const main = doc.createElement("div");
      main.className = "folder-pulse-ref-main";

      const lead = doc.createElement("div");
      lead.className = "folder-pulse-ref-lead";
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
      meta.className = "folder-pulse-ref-meta";

      const shaLink = doc.createElement("a");
      shaLink.className = "folder-pulse-ref-sha";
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
            className: "folder-pulse-ref-age",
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
      emptyLi.className = "folder-pulse-refs-empty";
      emptyLi.textContent = "No branches found.";
      branchesList.replaceChildren(emptyLi);
    }

    if (branches.items.length > PULSE_REFS_COLUMN_INITIAL_LIMIT) {
      const toggleBtn = doc.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn folder-pulse-refs-show-all";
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
      : tags.items.slice(0, PULSE_REFS_COLUMN_INITIAL_LIMIT);
    /** @type {HTMLLIElement[]} */
    const tagRows = [];
    for (const tag of visibleTags) {
      const li = doc.createElement("li");
      li.className = "folder-pulse-ref-item folder-pulse-tag-item";
      li.setAttribute("data-tag-name", tag.name);

      const main = doc.createElement("div");
      main.className = "folder-pulse-ref-main";

      const lead = doc.createElement("div");
      lead.className = "folder-pulse-ref-lead";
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
      meta.className = "folder-pulse-ref-meta";
      if (tag.commitHref && tag.shortOid) {
        const shaLink = doc.createElement("a");
        shaLink.className = "folder-pulse-ref-sha";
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
            className: "folder-pulse-ref-age",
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
      emptyLi.className = "folder-pulse-refs-empty";
      emptyLi.textContent = "No tags yet.";
      tagsList.replaceChildren(emptyLi);
    }

    if (tags.items.length > PULSE_REFS_COLUMN_INITIAL_LIMIT) {
      const toggleBtn = doc.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn folder-pulse-refs-show-all";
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

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen ||
      (typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true);
    const pulseSnap = pulseHandle?.get() ?? null;
    const commitBarsSnap = commitBarsHandle?.get() ?? null;
    const ghSnap =
      ghActivityHandle?.get() ??
      (isGithub && typeof mb.objects?.peekProjection === "function"
        ? (mb.objects.peekProjection({
            name: "github-activity",
            params: { window: activeWindow },
          }) ?? null)
        : null);
    const releasesSnap = releasesHandle?.get() ?? null;
    const ghContributorsSnap = githubContributorsHandle?.get() ?? null;
    const metaSnap =
      metaHandle?.get() ??
      (isGithub ? (mb.objects.get({ type: "repository", id: "root" }) ?? null) : null);

    const pulseError = pulseHandle?.error() ?? (pulseHandle?.freshness() === "error" ? true : null);
    const ghError = ghActivityHandle
      ? (ghActivityHandle.error() ?? (ghActivityHandle.freshness() === "error" ? true : null))
      : null;

    const desc = describePulseView(
      pulseSnap,
      ghSnap,
      metaSnap,
      refsSnapshot,
      {
        window: activeWindow,
        scope: activeScope,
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
        ghError,
        pinStale,
      },
    );

    paintChoiceGroups(desc.defaultBranch);
    paintFreshness(desc.freshness);
    paintNotice(desc.githubNotice, retryWith(ghActivityHandle));

    if (desc.status === "not_repo") {
      healthReporter.update(null, { isGithub: false });
    } else {
      const relObj =
        releasesSnap && typeof releasesSnap === "object"
          ? /** @type {Record<string, unknown>} */ (releasesSnap)
          : null;
      const releasesError = releasesHandle
        ? (releasesHandle.error() ?? (releasesHandle.freshness() === "error" ? true : null))
        : null;
      const releasesHealth = isGithub
        ? describeFolderGitHubState(relObj, {
            isGithub,
            pinStale,
            hasLocalData: true,
            hasCachedData: relObj?.state === "current" || relObj?.state === "stale",
            error: releasesError,
            fallbackText: "Could not load GitHub releases.",
          }).health
        : null;
      healthReporter.update(pickWorstFolderHealth(desc.githubHealth, releasesHealth), {
        isGithub,
        refreshing: desc.freshness.refreshing || desc.releases.refreshing,
      });
    }

    if (desc.status === "loading") {
      contentEl.hidden = true;
      if (lastStatusSig !== "loading") {
        lastStatusSig = "loading";
        const loading = mb.createLoadingProgress("missing", "Loading repository pulse");
        loading.classList.add("folder-pulse-loading");
        stateSlot.replaceChildren(loading);
      }
      stateSlot.hidden = false;
      return;
    }

    if (desc.status === "not_repo" || desc.status === "empty") {
      contentEl.hidden = true;
      const sig = desc.status;
      if (lastStatusSig !== sig) {
        lastStatusSig = sig;
        const empty = doc.createElement("p");
        empty.className = "folder-pulse-empty";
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
      contentEl.hidden = true;
      const sig = JSON.stringify(["error", desc.errorMessage, desc.errorRetryable]);
      if (lastStatusSig !== sig) {
        lastStatusSig = sig;
        const alert = doc.createElement("div");
        alert.className = "notice folder-pulse-notice";
        alert.setAttribute("data-severity", "error");
        alert.setAttribute("role", "alert");
        const msg = doc.createElement("span");
        msg.textContent = desc.errorMessage ?? "Could not load repository pulse.";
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
      }
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    lastStatusSig = "";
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
    if (active) {
      releasesSentinel.sync();
    }
    const slot = findCounterpartSlot();
    if (!slot || typeof mb.mountCounterpart !== "function") {
      return;
    }
    if (active) {
      claimedCounterpart = true;
      void mb.mountCounterpart(slot, currentPathname(), { view: "pulse" });
    } else if (claimedCounterpart) {
      claimedCounterpart = false;
      void mb.mountCounterpart(slot, currentPathname(), { releaseView: "pulse" });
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
    const parsed = parsePulseFragment(target.fragment);
    if (!parsed.matched) {
      return;
    }
    let changed = false;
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
    clearPulseRefsCache();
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

  acquirePulse();
  syncCommitBarsForPulse();
  syncBranchesForGhActivity();
  void loadRefs();
  if (!settledPulseSheets.has(doc)) {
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
    refsController?.abort();
    refsController = null;
    resolveInitial();
    unbindToolbarControls();
    unbindChartsControls();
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
        void mb.mountCounterpart(slot, mountedPagePath, { releaseView: "pulse" });
      }
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:navigation-fragment", onNavigationFragment);
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    unsubPulse();
    pulseHandle?.release();
    pulseHandle = null;
    releaseCommitBars();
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
    releasesLoadingMore = false;
    releasesCanLoadMore = false;
    releasesLoadMoreError = null;
    releasesSentinel.dispose();
    releaseDomCache.clear();
    releaseNotesCache.clear();
    expandedReleaseIds.clear();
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
    releasesSentinel.sync();
  }

  return Object.freeze({
    ready,
    async refresh() {
      if (disposed) {
        return false;
      }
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
      jobs.push(loadRefs({ bypassCache: true }).catch(() => undefined));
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
