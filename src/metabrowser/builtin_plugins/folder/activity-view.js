// Lazy-loaded streamlined `Activity` (`Y`) root folder view: dedicated chronological Activity Feed.
//
// Starts immediately at the top with zero telemetry, releases, or branch/tag bands above it:
// - Toolbar: timeframe chips (`24h`..`All`), branch scope (`Default branch`, `All branches`),
//   clearable contributor filter chip (`#activity&actor=...`), and quiet freshness age cue.
// - Source coverage bar and pre-kind filter chips (`counts_by_kind`).
// - Day-grouped clumped stream mounted on `mb.objects.mountList` (`Today`, `Yesterday`, `<Date>`),
//   expandable inline disclosures via `/api/updates/item` (subscribing live to
//   `"github-contributors"` while open), `.git-ref` and `.git-commit-sha` pills, and `Load more`.
//
// Loads `activity.css` on demand, routes `.view-header-end[data-counterpart]` to
// `view: "activity"` (`/activity`) while active, preserves avatar `<img>` nodes across repaints,
// and wires into the shell's single navigation Refresh (`refresh() => Promise<true>`).

import {
  ACTIVITY_DEFAULT_WINDOW,
  ACTIVITY_FEED_PAGE_LIMIT,
  ACTIVITY_WINDOWS,
  describeActivityView,
  describeFeedRow,
  findActivityKindGroup,
  formatActivityFragment,
  formatLocalDaySection,
  isActivityWindow,
  parseActivityFragment,
  safeHttpUrl,
  safeRelativeHref,
} from "./activity-model.js";
import {
  createFolderHealthReporter,
  createGitHubNoticePainter,
  describeFolderGitHubState,
  pickWorstFolderHealth,
  retryWith,
} from "./github-notice.js";
import {
  buildActivityMemberList,
  createPreservedActorState,
  exactTimestampTip,
  headingTallyHtml,
  patchPreservedActorIdentity,
} from "./pulse-digest-rows.js";

const FIRST_PAINT_WAIT_MS = 100;
// Bounds stylesheet wait in environments where `<link>` implements `sheet` without firing `load`.
const STYLESHEET_WAIT_CAP_MS = 250;

/** The Activity contributor filter-chip remove control glyph (matches table chips' `x` icon). */
const ACTIVITY_REMOVE_GLYPH = // Lucide `x`
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

/**
 * Build a static `.git-ref` chip via `mb.refChip` for clickable feed rows (falling back cleanly
 * if a stripped browserless test mock omits `mb.refChip`).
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
  const el = doc.createElement("span");
  el.className = `git-ref git-ref-${kind}`;
  const label = doc.createElement("span");
  label.className = "git-ref-label";
  label.textContent = options.label ?? name;
  el.append(label);
  return el;
}

/** @type {WeakMap<Document, Promise<void>>} */
const loadedSheets = new WeakMap();
/** @type {WeakSet<Document>} */
const settledSheets = new WeakSet();

/**
 * Load `activity.css` once per document without adding any bytes to startup or to folders
 * that never open the Activity tab.
 *
 * @param {Document} doc
 * @returns {Promise<void>}
 */
export function ensureActivityStyles(doc) {
  let pending = loadedSheets.get(doc);
  if (!pending) {
    const href = new URL("./activity.css", import.meta.url).href;
    const existing =
      typeof doc.querySelector === "function"
        ? doc.querySelector(`link[rel="stylesheet"][href="${href}"]`)
        : null;
    let failedSync = false;
    if (existing) {
      if (!("sheet" in existing) || /** @type {HTMLLinkElement} */ (existing).sheet) {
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
            if (loadedSheets.get(doc) === pending) {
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
      if (!("sheet" in link)) {
        doc.head.append(link);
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
            if (loadedSheets.get(doc) === pending) {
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
      loadedSheets.set(doc, pending);
    }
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
 * Read the repository's true default branch from an already-cached `"repo-metadata"` or
 * `"git-pulse"` snapshot in `mb.objects` without issuing any extra HTTP requests.
 *
 * Never falls back to checked-out `METABROWSER_REPOSITORY_CONTEXT.branch` or
 * `METABROWSER_SOURCE_PIN.ref`, which describe the served HEAD or pinned ref rather than the
 * repository's default branch.
 *
 * @param {MetabrowserObjectsApi | null | undefined} store
 * @returns {string | null}
 */
function readCachedDefaultBranch(store) {
  if (!store) {
    return null;
  }
  if (typeof store.get === "function") {
    const rootRepo = store.get({ type: "repository", id: "root" });
    if (rootRepo && typeof rootRepo === "object") {
      const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (rootRepo));
      const standing =
        rec.standing && typeof rec.standing === "object"
          ? /** @type {Record<string, unknown>} */ (rec.standing)
          : null;
      if (typeof standing?.default_branch === "string" && standing.default_branch.trim()) {
        return standing.default_branch.trim();
      }
    }
  }
  if (typeof store.peekProjection === "function") {
    const metaSnap = store.peekProjection({ name: "repo-metadata" });
    if (metaSnap && typeof metaSnap === "object") {
      const repo = /** @type {Record<string, unknown>} */ (metaSnap).repository;
      const standing =
        repo && typeof repo === "object"
          ? /** @type {Record<string, unknown>} */ (repo).standing
          : null;
      const branch =
        standing && typeof standing === "object"
          ? /** @type {Record<string, unknown>} */ (standing).default_branch
          : null;
      if (typeof branch === "string" && branch.trim()) {
        return branch.trim();
      }
    }
    const pulseSnap = store.peekProjection({ name: "git-pulse" });
    if (pulseSnap && typeof pulseSnap === "object") {
      const branch = /** @type {Record<string, unknown>} */ (pulseSnap).default_branch;
      if (typeof branch === "string" && branch.trim()) {
        return branch.trim();
      }
    }
  }
  return null;
}

/**
 * Register `"event"` and `"update"` wide-row views on *store* once so `mb.objects.mountList`
 * paints Activity Feed rows with preserved avatar `<img>` DOM nodes across repaints.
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

    const badgeEl =
      typeof mb.statusBadge === "function"
        ? mb.statusBadge("", { className: "folder-activity-kind-badge", doc })
        : (() => {
            const el = doc.createElement("span");
            el.className = "file-header-badge folder-activity-kind-badge";
            return el;
          })();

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
      if (desc.href && frame.element.getAttribute("href") !== desc.href) {
        frame.element.setAttribute("href", desc.href);
      }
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
            repository: mb.repository,
          }),
        paint: paintRow,
      });
    }
  }
}

/**
 * Render and mount the streamlined `Activity` (`Y`) root folder view into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   isGithub?: boolean,
 *   defaultBranch?: string | null,
 *   pagePath?: string,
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
  /** @returns {string | null} */
  const resolveDefaultBranch = () =>
    options.defaultBranch !== undefined
      ? options.defaultBranch
      : readCachedDefaultBranch(mb.objects);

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

  let disposed = false;
  let claimedCounterpart = false;
  let loadingMore = false;
  let pinChangedEventSeen =
    typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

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
  paintChoiceGroups(resolveDefaultBranch());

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
            acquireGhActivity();
            acquireUpdates();
            repaint();
          } else if (key === "activity-scope" && (value === "default" || value === "all")) {
            if (activeScope === value) {
              return;
            }
            activeScope = value;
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

  // Dedicated Chronological Activity Feed (immediately at top; zero bands above it)
  const feedBand = doc.createElement("section");
  feedBand.className = "folder-activity-feed";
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
  const paginationSentinelHost = doc.createElement("div");
  paginationSentinelHost.className = "folder-activity-pagination-sentinel";
  paginationRow.append(paginationText, paginationSentinelHost);

  feedBand.append(feedHead, kindChipsBar, feedListHost, paginationRow);

  let canLoadMore = false;
  /** @type {string | null} */
  let loadMoreError = null;
  const paginationSentinel = mb.mountInfiniteScrollSentinel(paginationSentinelHost, {
    label: "Loading older activity",
    canLoadMore: () => canLoadMore,
    isLoading: () => loadingMore,
    hasError: () => loadMoreError !== null,
    errorMessage: () => loadMoreError ?? "Could not read the next page.",
    onLoadMore: () => loadNextFeedPage(),
    onRetry: () => loadNextFeedPage(),
    doc,
  });

  contentEl.append(feedBand);
  root.append(toolbar, noticeSlot, stateSlot, contentEl);

  // ── Shared projection handles ─────────────────────────────────────────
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
  /** @type {string | null} */
  let lastSeenGhRevision = null;
  /** @type {string | null} */
  let lastRefreshedUpdatesForGhRev = null;
  let sawGhRefreshing = false;
  let inManualRefresh = false;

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
  const unsubRootRepo =
    options.defaultBranch === undefined && typeof mb.objects?.subscribe === "function"
      ? mb.objects.subscribe({ type: "repository", id: "root" }, () => repaint())
      : () => {};

  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  const healthReporter = createFolderHealthReporter(mb, "folder.activity");
  const paintNotice = createGitHubNoticePainter(
    noticeSlot,
    "notice folder-activity-notice",
    mb.savedGitHubData,
  );
  let lastStatusSig = "";
  let lastFreshnessSig = "";
  let lastActiveFiltersSig = "";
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
   * Lazily fetch `/api/updates/item` when a clumped `UpdateRow` is expanded inside the feed.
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
      if (
        (relHref === "/view/" || relHref === "/view/#pulse-releases") &&
        object.type === "event"
      ) {
        const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
        if (rec.kind === "release" && typeof mb.navigation?.open === "function") {
          void mb.navigation.open({ path: "", fragment: "pulse-releases" }, { viewId: "pulse" });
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
            repaint();
          })
          .catch(() => {})
      : Promise.resolve();

  // ── Projection acquisition helpers ────────────────────────────────────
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
    if (ACTIVITY_FEED_PAGE_LIMIT !== 50) {
      params.limit = String(ACTIVITY_FEED_PAGE_LIMIT);
    }
    const nextKey = JSON.stringify(params);
    if (updatesHandle && nextKey === updatesKey) {
      return;
    }
    loadingMore = false;
    loadMoreError = null;
    paginationSentinel.sync();
    unsubUpdates();
    updatesHandle?.release();
    updatesKey = nextKey;
    updatesHandle = mb.objects.projection({ name: "updates", params });
    unsubUpdates = updatesHandle.subscribe(() => {
      handleGhActivitySettlement();
      repaint();
    });
    // When both `github-activity` (e.g. Overview idle preload) and a stale local-only `updates`
    // snapshot are already `"current"` in `mb.objects`, `subscribe()` will not fire again on
    // mount or filter switch; run the settlement check synchronously once both handles are bound.
    handleGhActivitySettlement();
  }

  function acquireGhActivity() {
    if (!isGithub) {
      return;
    }
    const params = { window: activeWindow };
    const nextKey = JSON.stringify(params);
    if (ghActivityHandle && nextKey === ghActivityKey) {
      return;
    }
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityKey = nextKey;
    lastSeenGhRevision = null;
    sawGhRefreshing = false;
    ghActivityHandle = mb.objects.projection({ name: "github-activity", params });
    unsubGhActivity = ghActivityHandle.subscribe(() => {
      handleGhActivitySettlement();
      repaint();
    });
  }

  /**
   * Automatically refresh `"updates"` once whenever `"github-activity"` settles with a newer
   * content-derived `revision` (or arrives already `"current"` while `"updates"` still reports
   * `github-activity` as non-ready) so freshly fetched GitHub events appear in the feed
   * immediately without firing duplicate `/api/updates` calls while a refresh is starting.
   */
  function handleGhActivitySettlement() {
    if (!isGithub || disposed || !ghActivityHandle) {
      return;
    }
    const ghFreshness = ghActivityHandle.freshness();
    if (ghFreshness === "pending") {
      return;
    }
    const snap = ghActivityHandle.get();
    if (!snap || typeof snap !== "object") {
      if (ghFreshness === "refreshing") {
        sawGhRefreshing = true;
      }
      return;
    }
    const rec = /** @type {Record<string, unknown>} */ (snap);
    if (rec.refreshing === true || ghFreshness === "refreshing") {
      // While only the handle's own request is in flight (the automatic POST its read
      // sent), the revision shown is the one the feed was built beside: note it, so an
      // answer that leaves it unchanged is not taken for new GitHub activity.
      const shown = typeof rec.revision === "string" && rec.revision ? rec.revision : null;
      if (rec.refreshing !== true && lastSeenGhRevision === null && shown !== null) {
        lastSeenGhRevision = shown;
      }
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
    // Never fire a duplicate `/api/updates` when `github-activity` is still `"stale"` before
    // `POST /api/plugin/github/activity-refresh` flips `refreshing: true`: wait until the
    // background refresh actually settles (`refreshing: true -> false`) or arrives `"current"`.
    if (rec.state === "stale" && !sawGhRefreshing) {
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
    const settledFromRefresh =
      sawGhRefreshing &&
      (prevRev === null || rev !== prevRev || (rec.state === "current" && updatesHasPendingGh));
    const revChanged = prevRev !== null && rev !== prevRev;
    const currentAheadOfUpdates = rec.state === "current" && updatesHasPendingGh;
    const revKey = `${updatesKey}\0${rev}`;
    const shouldRefreshUpdates =
      revKey !== lastRefreshedUpdatesForGhRev &&
      (settledFromRefresh || revChanged || currentAheadOfUpdates);
    sawGhRefreshing = false;
    if (shouldRefreshUpdates && updatesHandle && !pinChangedEventSeen) {
      lastRefreshedUpdatesForGhRev = revKey;
      void updatesHandle.refresh().catch(() => {});
    }
  }

  async function loadNextFeedPage() {
    if (disposed || loadingMore || !updatesHandle) {
      return;
    }
    const handle = updatesHandle;
    const snap = handle.get();
    const rec =
      snap && typeof snap === "object" ? /** @type {Record<string, unknown>} */ (snap) : null;
    const nextAfter =
      typeof rec?.next_after === "string" && rec.next_after.length > 0 ? rec.next_after : null;
    if (!nextAfter) {
      return;
    }
    const prevGeneration =
      typeof rec?.generation === "string" && rec.generation.length > 0 ? rec.generation : null;
    const prevCount = Array.isArray(rec?.rows) ? rec.rows.length : 0;
    loadingMore = true;
    loadMoreError = null;
    paginationSentinel.sync();
    try {
      const refreshed = await handle.refresh({ after: nextAfter });
      // If a silent background sync shifted the feed generation mid-pagination (`409 updates_stale`),
      // the projection restarted cleanly at page 1 with a fresh generation and cursor; follow up
      // once against the fresh cursor so automatic pagination still appends page 2 cleanly.
      // Guard on `refreshed === handle.get()` and `!inManualRefresh` so pagination superseded by
      // a bare refresh (`refreshed === undefined`) never triggers a spurious page 2.
      if (
        !disposed &&
        !inManualRefresh &&
        updatesHandle === handle &&
        refreshed &&
        typeof refreshed === "object" &&
        refreshed === handle.get()
      ) {
        const afterRec = /** @type {Record<string, unknown>} */ (refreshed);
        const afterGeneration =
          typeof afterRec.generation === "string" && afterRec.generation.length > 0
            ? afterRec.generation
            : null;
        const afterCount = Array.isArray(afterRec.rows) ? afterRec.rows.length : 0;
        const freshAfter =
          typeof afterRec.next_after === "string" && afterRec.next_after.length > 0
            ? afterRec.next_after
            : null;
        if (
          prevGeneration !== null &&
          afterGeneration !== null &&
          afterGeneration !== prevGeneration &&
          afterCount <= prevCount &&
          freshAfter !== null &&
          freshAfter !== nextAfter
        ) {
          await handle.refresh({ after: freshAfter });
        }
      }
    } catch {
      if (!disposed && updatesHandle === handle) {
        loadMoreError = "Could not read the next page.";
      }
    } finally {
      if (!disposed && updatesHandle === handle) {
        loadingMore = false;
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
    const sig = JSON.stringify([desc.actorFilter, desc.actorLabel]);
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
      const labelEl = doc.createElement("span");
      labelEl.textContent = `Contributor: ${desc.actorLabel}`;
      const removeEl = doc.createElement("span");
      removeEl.className = "folder-activity-chip-remove";
      removeEl.setAttribute("aria-hidden", "true");
      removeEl.innerHTML = ACTIVITY_REMOVE_GLYPH;
      btn.append(labelEl, removeEl);
      btn.addEventListener("click", () => {
        setActorFilter(null);
      });
      chips.push(btn);
    }
    activeFiltersWrap.replaceChildren(...chips);
    activeFiltersWrap.hidden = chips.length === 0;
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

    canLoadMore = Boolean(feedListHandle && feed.hasMore);
    if (canLoadMore || loadingMore || loadMoreError !== null) {
      if (canLoadMore) {
        paginationText.textContent = `Showing ${mb.formatInteger(feed.rows.length)} items`;
      }
      paginationRow.hidden = false;
    } else {
      paginationRow.hidden = true;
    }
    paginationSentinel.sync();
  }

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen ||
      (typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true);
    const updatesSnap = updatesHandle?.get() ?? null;
    const ghSnap = ghActivityHandle?.get() ?? null;
    const ghContributorsSnap = readGithubContributorsSnap();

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
      updatesSnap,
      ghSnap,
      {
        window: activeWindow,
        scope: activeScope,
        kindGroup: activeKindGroup,
        actorFilter,
      },
      {
        isGithub,
        defaultBranch: resolveDefaultBranch(),
        githubContributorsSnapshot: ghContributorsSnap,
        updatesError,
        ghError,
        updatesLoading,
        githubInFlight: ghActivityHandle
          ? mb.refreshWork(ghActivityHandle).state === "in_flight"
          : false,
        pinStale,
      },
    );

    paintChoiceGroups(desc.defaultBranch);
    paintActiveFilterChips(desc);
    paintFreshness(desc.freshness);
    paintNotice(desc.githubNotice, retryWith(ghActivityHandle));

    if (desc.status === "not_repo") {
      healthReporter.update(null, { isGithub: false });
    } else {
      const contribObj =
        ghContributorsSnap && typeof ghContributorsSnap === "object"
          ? /** @type {Record<string, unknown>} */ (ghContributorsSnap)
          : null;
      const contribError = githubContributorsHandle
        ? (githubContributorsHandle.error() ??
          (githubContributorsHandle.freshness() === "error" ? true : null))
        : null;
      const contribHealth = isGithub
        ? describeFolderGitHubState(contribObj, {
            isGithub,
            pinStale,
            hasLocalData: true,
            hasCachedData: contribObj?.state === "current" || contribObj?.state === "stale",
            error: contribError,
            fallbackText: "Could not load GitHub contributor profiles.",
          }).health
        : null;
      healthReporter.update(pickWorstFolderHealth(desc.githubHealth, contribHealth), {
        isGithub,
        refreshing: desc.freshness.refreshing,
      });
    }

    if (desc.status === "loading") {
      contentEl.hidden = true;
      if (lastStatusSig !== "loading") {
        lastStatusSig = "loading";
        const loading = mb.createLoadingProgress("missing", "Loading repository activity");
        loading.classList.add("folder-activity-loading");
        stateSlot.replaceChildren(loading);
      }
      stateSlot.hidden = false;
      return;
    }

    if (desc.status === "not_repo") {
      contentEl.hidden = true;
      if (lastStatusSig !== "not_repo") {
        lastStatusSig = "not_repo";
        const empty = doc.createElement("p");
        empty.className = "folder-activity-empty";
        empty.textContent = "This folder is not a Git repository.";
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
        alert.className = "notice folder-activity-notice";
        alert.setAttribute("data-severity", "error");
        alert.setAttribute("role", "alert");
        const msg = doc.createElement("span");
        msg.textContent = desc.errorMessage ?? "Could not load repository activity.";
        alert.append(msg);
        if (desc.errorRetryable && updatesHandle) {
          const retry = doc.createElement("button");
          retry.type = "button";
          retry.className = "btn";
          retry.textContent = "Retry";
          retry.addEventListener("click", () => {
            void updatesHandle?.refresh().catch(() => {});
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

    paintFeedBand(desc.feed);
    resolveInitial();
  }

  // ── Counterpart URL switching while active ────────────────────────────
  /** @param {boolean} active */
  const handleActiveChange = (active) => {
    if (disposed) {
      return;
    }
    if (active) {
      paginationSentinel.sync();
    }
    const slot = findCounterpartSlot();
    if (!slot || typeof mb.mountCounterpart !== "function") {
      return;
    }
    if (active) {
      claimedCounterpart = true;
      void mb.mountCounterpart(slot, currentPathname(), { view: "activity" });
    } else if (claimedCounterpart) {
      claimedCounterpart = false;
      void mb.mountCounterpart(slot, currentPathname(), { releaseView: "activity" });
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
    if (parsed.actor !== actorFilter) {
      actorFilter = parsed.actor;
      acquireUpdates();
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

  acquireGhActivity();
  acquireUpdates();
  if (!settledSheets.has(doc)) {
    await stylesReady;
  }
  container.replaceChildren(root);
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
    healthReporter.dispose();
    lastStatusSig = "";
    clearTimeout(readyTimer);
    resolveInitial();
    unbindToolbarControls();
    unbindKindControls();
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
        void mb.mountCounterpart(slot, mountedPagePath, { releaseView: "activity" });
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
    for (const cleanupChild of [...activeChildDisposers]) {
      cleanupChild();
    }
    activeChildDisposers.clear();
    feedListHandle?.dispose();
    feedListHandle = null;
    feedCollectionListeners.clear();
    unsubUpdates();
    updatesHandle?.release();
    updatesHandle = null;
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityHandle = null;
    unsubGithubContributors();
    githubContributorsHandle?.release();
    githubContributorsHandle = null;
    unsubRootRepo();
    if (
      mb.objects &&
      feedContributorsSnapshotByStore.get(mb.objects) === readGithubContributorsSnap
    ) {
      feedContributorsSnapshotByStore.delete(mb.objects);
    }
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
        if (ghActivityHandle) {
          await ghActivityHandle.refresh({ retry: true }).catch(() => undefined);
        }
        // Refresh updates once after GitHub activity settles so freshly fetched items appear immediately.
        if (!disposed && updatesHandle) {
          if (lastSeenGhRevision) {
            lastRefreshedUpdatesForGhRev = `${updatesKey}\0${lastSeenGhRevision}`;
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
