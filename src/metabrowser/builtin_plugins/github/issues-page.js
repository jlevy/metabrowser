// The `/issues` wide-row collection page and `mb.objects` issue bindings.
//
// Registers the `issue` object type, the shared `issues` collection, and the
// `("issue", "wide-row")` view (`describeIssueWideRow` + `paintIssueWideRow`) on
// `mb.objects`. Mounted at `/issues` inside the SDK view-header frame
// (`mb.mountViewHeaderFrame`) on `mb.objects.mountList`, using the shared faceted filter,
// search, sort, and density toolbar (`github-list-chrome.js`).

import { describeGitHubEntity, renderCommentTally } from "./entity-presentation.js";
import {
  createListPageShell,
  createListStateTabs,
  defaultListQuery,
  describeListEmptyState,
  formatListPageHref,
  formatMatchingCountParts,
  hasActiveListFilters,
  hasCustomServerQuery,
  mountListToolbar,
  parseListQueryFromSearch,
  partitionRowLabels,
  renderAssigneeStack,
  renderListHeaderLine,
  renderListPageEmpty,
  renderMilestonePill,
  renderSubIssuesCue,
} from "./github-list-chrome.js";
import { issueKeep, prefetchIssueBundle } from "./issue-page.js";
import { issueStateIcon } from "./issue-state.js";
import {
  createIssuesController,
  getActiveIssuesPanel,
  ISSUE_PREFETCH_TOP_ROWS,
  issuesRequest,
  subscribeActiveIssuesPanel,
} from "./issues-panel.js";
import { isPlainClick, labelChip, tipWhenCut } from "./pull-page.js";
import { repositoryName } from "./pulls-panel.js";

const VALID_ISSUE_STATES = new Set(["open", "closed"]);
const VALID_FILTERS = new Set(["open", "closed", "all"]);
const SAFE_ISSUE_HREF_RE = /^\/issue\/[1-9][0-9]{0,9}(?:$|[?#])/;
const AGE_RETELL_MS = 60_000;

/** @param {unknown} rawHref @param {number} number */
function safeIssueHref(rawHref, number) {
  if (typeof rawHref === "string" && SAFE_ISSUE_HREF_RE.test(rawHref)) {
    return rawHref;
  }
  return `/issue/${number}`;
}

/**
 * @typedef {{
 *   number: number,
 *   href: string,
 *   state: import("./issue-state.js").IssueDisplayState,
 *   stateLabel: string,
 *   title: string,
 *   author: {
 *     name: string,
 *     login: string | null,
 *     avatarUrl: string | null,
 *     isBot: boolean,
 *     contributorId: string | null,
 *   },
 *   issueType: {name: string, color: string | null, description: string | null} | null,
 *   labels: {name: string, color: string | null, style: string | null, tip: string | null}[],
 *   assignees: Array<{name?: string | null, login?: string | null, avatar_url?: string | null}>,
 *   milestone: string | null,
 *   subIssues: {total: number, completed: number, percent_completed: number} | null,
 *   commentsCount: number,
 *   reactionsCount: number,
 *   ageTimestamp: string | null,
 *   ageVerb: "opened" | "closed",
 *   density: "default" | "compact",
 * }} IssueWideRowDescription
 */

/**
 * Strict normalizer registered for the `issue` object type on `mb.objects`.
 *
 * @param {unknown} raw
 * @returns {MetabrowserObjectRecord}
 */
export function normalizeIssueObject(raw) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    throw new TypeError("issue object must be a plain object");
  }
  const obj = /** @type {Record<string, any>} */ (raw);
  if (typeof obj.number !== "number" || !Number.isInteger(obj.number) || obj.number <= 0) {
    throw new TypeError("issue requires a positive integer number");
  }
  const rawState = typeof obj.state === "string" ? obj.state.toLowerCase() : "";
  if (!VALID_ISSUE_STATES.has(rawState)) {
    throw new TypeError(`issue has invalid state ${String(obj.state)}`);
  }
  if (!Array.isArray(obj.labels)) {
    throw new TypeError("issue requires labels array");
  }
  return /** @type {MetabrowserObjectRecord} */ ({
    ...obj,
    href: safeIssueHref(obj.href, obj.number),
  });
}

/**
 * Pure description of one issue in the `wide-row` shape (`describe` of
 * `mb.objects.registerView("issue", "wide-row", ...)`).
 *
 * @param {Record<string, any>} object
 * @param {{density?: "default" | "compact"}} [ctx]
 * @returns {IssueWideRowDescription}
 */
export function describeIssueWideRow(object, ctx = {}) {
  const entity = describeGitHubEntity("issue", object);
  const state = /** @type {import("./issue-state.js").IssueDisplayState} */ (entity.displayState);
  const isClosed = state !== "open";
  const ageTimestamp =
    isClosed && entity.closedAt !== null ? entity.closedAt : (entity.createdAt ?? entity.updatedAt);

  return {
    number: entity.number,
    href: entity.href,
    state,
    stateLabel: entity.stateLabel,
    title: entity.title,
    author: entity.author,
    issueType: entity.issueType,
    labels: entity.labels,
    assignees: entity.assignees,
    milestone: entity.milestone,
    subIssues: entity.subIssues,
    commentsCount: entity.commentsCount,
    reactionsCount: entity.reactionsCount,
    ageTimestamp,
    ageVerb: isClosed ? "closed" : "opened",
    density: ctx.density === "compact" ? "compact" : "default",
  };
}

/**
 * Paint one `wide-row` issue into `mountList`'s four slots (`lead`, `title`, `meta`, `trail`).
 *
 * @param {MetabrowserObjectRowFrame} frame
 * @param {IssueWideRowDescription} initial
 * @param {MetabrowserPublicSdk | null} mb
 * @returns {{update(next: unknown): void, dispose(): void}}
 */
export function paintIssueWideRow(frame, initial, mb) {
  const doc = frame.element.ownerDocument;
  const listening = new AbortController();

  const leadWrap = doc.createElement("span");
  leadWrap.className = "github-issue-wide-state";
  frame.slots.lead.replaceChildren(leadWrap);

  const titleText = doc.createElement("span");
  titleText.className = "github-issue-wide-title-text";
  tipWhenCut(titleText, listening.signal);
  const typePill = doc.createElement("span");
  typePill.className = "github-issue-type-pill";
  typePill.hidden = true;
  const labelsEl = doc.createElement("span");
  labelsEl.className = "github-pull-wide-labels";
  frame.slots.title.replaceChildren(titleText, typePill, labelsEl);

  const authorHost = doc.createElement("span");
  authorHost.className = "github-pull-wide-author";
  const milestoneHost = doc.createElement("span");
  milestoneHost.className = "github-milestone-pill";
  milestoneHost.hidden = true;
  const subIssuesHost = doc.createElement("span");
  subIssuesHost.className = "github-sub-issues-cue";
  subIssuesHost.hidden = true;
  const ageHost = doc.createElement("span");
  ageHost.className = "github-pull-wide-age";
  const commentsHost = doc.createElement("span");
  commentsHost.className = "github-comment-count";
  commentsHost.hidden = true;
  frame.slots.meta.replaceChildren(authorHost, milestoneHost, subIssuesHost, ageHost, commentsHost);

  // Trailing column (`mb-zm0p`): upper-right `[Assignees] #N` matching PR overview & nav.
  const assigneesHost = doc.createElement("span");
  assigneesHost.className = "github-assignee-stack";
  assigneesHost.hidden = true;
  const numberEl = doc.createElement("span");
  numberEl.className = "github-issue-wide-number";
  const trailTop = doc.createElement("span");
  trailTop.className = "github-issue-wide-trail-top";
  trailTop.append(assigneesHost, numberEl);
  frame.slots.trail.replaceChildren(trailTop);

  /** @type {string | null} */
  let lastState = null;
  /** @type {string | null} */
  let lastTitle = null;
  /** @type {string | null} */
  let lastTypeKey = null;
  /** @type {string | null} */
  let lastLabelsKey = null;
  /** @type {string | null} */
  let lastAuthorKey = null;
  /** @type {string | null} */
  let lastMilestone = null;
  /** @type {string | null} */
  let lastSubIssuesKey = null;
  /** @type {string | null} */
  let lastAgeKey = null;
  /** @type {string | null} */
  let lastAssigneesKey = null;
  /** @type {number | null} */
  let lastComments = null;

  /** @param {IssueWideRowDescription} desc */
  function update(desc) {
    if (desc.state !== lastState) {
      lastState = desc.state;
      leadWrap.replaceChildren(issueStateIcon(desc.state, { named: true }));
    }

    numberEl.textContent = `#${desc.number}`;

    if (desc.title !== lastTitle) {
      lastTitle = desc.title;
      if (mb && typeof mb.titleNodes === "function") {
        titleText.replaceChildren(...mb.titleNodes(desc.title));
      } else {
        titleText.textContent = desc.title;
      }
    }

    const typeKey = desc.issueType ? `${desc.issueType.name}:${desc.issueType.color ?? ""}` : "";
    if (typeKey !== lastTypeKey) {
      lastTypeKey = typeKey;
      if (desc.issueType) {
        typePill.hidden = false;
        typePill.textContent = desc.issueType.name;
        if (desc.issueType.color) {
          typePill.dataset.issueTypeColor = desc.issueType.color;
        } else {
          delete typePill.dataset.issueTypeColor;
        }
        if (desc.issueType.description) {
          typePill.setAttribute("data-tip-text", desc.issueType.description);
        } else {
          typePill.removeAttribute("data-tip-text");
        }
      } else {
        typePill.hidden = true;
        typePill.textContent = "";
      }
    }

    const labelsKey = desc.labels
      .map((l) => `${l.name}\x1f${l.color ?? ""}\x1f${l.tip ?? ""}`)
      .join("\0");
    if (labelsKey !== lastLabelsKey) {
      lastLabelsKey = labelsKey;
      if (desc.labels.length === 0) {
        labelsEl.hidden = true;
        labelsEl.replaceChildren();
      } else {
        labelsEl.hidden = false;
        const { visible, overflowCount, overflowTip } = partitionRowLabels(desc.labels);
        const chips = visible.map((label) => labelChip(label, { compact: true }));
        if (overflowCount > 0) {
          const more = doc.createElement("span");
          more.className = "github-label-overflow";
          more.textContent = `+${overflowCount}`;
          if (overflowTip) {
            more.setAttribute("data-tip-text", overflowTip);
          }
          chips.push(more);
        }
        labelsEl.replaceChildren(...chips);
      }
    }

    const authorKey = `${desc.author.name}\0${desc.author.avatarUrl ?? ""}\0${desc.author.isBot}`;
    if (authorKey !== lastAuthorKey) {
      lastAuthorKey = authorKey;
      /** @type {Node[]} */
      const parts = [];
      if (mb && typeof mb.actorIdentity === "function") {
        parts.push(mb.actorIdentity(desc.author.name, { avatar: desc.author.avatarUrl }));
      } else {
        const strong = doc.createElement("strong");
        strong.className = "actor-name";
        strong.textContent = desc.author.name;
        parts.push(strong);
      }
      if (desc.author.isBot) {
        const bot = doc.createElement("span");
        bot.className = "file-header-badge github-role-badge";
        bot.textContent = "Bot";
        parts.push(bot);
      }
      authorHost.replaceChildren(...parts);
    }

    const milestoneKey = `${desc.density}:${desc.milestone ?? ""}`;
    if (milestoneKey !== lastMilestone) {
      lastMilestone = milestoneKey;
      renderMilestonePill(milestoneHost, desc.density === "compact" ? null : desc.milestone, doc);
    }

    const subKey = `${desc.density}:${desc.subIssues ? `${desc.subIssues.completed}/${desc.subIssues.total}` : ""}`;
    if (subKey !== lastSubIssuesKey) {
      lastSubIssuesKey = subKey;
      renderSubIssuesCue(subIssuesHost, desc.density === "compact" ? null : desc.subIssues, doc);
    }

    const ageKey = `${desc.ageVerb}:${desc.ageTimestamp ?? ""}`;
    if (ageKey !== lastAgeKey) {
      lastAgeKey = ageKey;
      const epoch = desc.ageTimestamp ? Date.parse(desc.ageTimestamp) / 1000 : Number.NaN;
      if (Number.isFinite(epoch) && mb && typeof mb.ageLabel === "function") {
        const verbLabel = desc.ageVerb === "closed" ? "Closed" : "Opened";
        const exact =
          typeof mb.formatTimestamp === "function" ? mb.formatTimestamp(epoch) : desc.ageTimestamp;
        const ageEl = mb.ageLabel(epoch, exact ? { tip: `${verbLabel} ${exact}` } : undefined);
        ageEl.setAttribute("data-age-at", String(epoch));
        ageHost.replaceChildren(ageEl);
      } else {
        ageHost.textContent = desc.ageTimestamp ?? "";
      }
    }

    const assigneesKey = desc.assignees
      .map((a) => `${a.login ?? a.name ?? ""}:${a.avatar_url ?? ""}`)
      .join("\0");
    if (assigneesKey !== lastAssigneesKey) {
      lastAssigneesKey = assigneesKey;
      renderAssigneeStack(assigneesHost, desc.assignees, doc);
    }

    if (desc.commentsCount !== lastComments) {
      lastComments = desc.commentsCount;
      renderCommentTally(commentsHost, desc.commentsCount, { doc, mb, density: "overview" });
    }
  }

  update(initial);
  return {
    update: /** @type {(next: unknown) => void} */ (update),
    dispose() {
      listening.abort();
    },
  };
}

/**
 * Wrap an issues controller as a `MetabrowserCollectionSource` for `mb.objects`.
 *
 * @param {() => ReturnType<typeof createIssuesController> | null} getController
 * @param {{subscribeController?: (onChange: () => void) => () => void}} [options]
 * @returns {MetabrowserCollectionSource & {pause(): void, resume(): void}}
 */
export function createIssuesCollectionSource(getController, options = {}) {
  /** @type {Set<() => void>} */
  const listeners = new Set();
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {ReturnType<typeof createIssuesController> | null} */
  let attached = null;
  let paused = false;
  let released = false;

  const emit = () => {
    for (const listener of [...listeners]) {
      try {
        listener();
      } catch (error) {
        console.error("issues collection subscriber error", error);
      }
    }
  };

  /** @param {boolean} [notifyOnChange] */
  function bind(notifyOnChange = false) {
    if (released || paused) {
      return null;
    }
    const next = getController();
    if (next === attached) {
      return next;
    }
    unsubController?.();
    detachSurface?.();
    unsubController = null;
    detachSurface = null;
    attached = next;
    if (attached !== null) {
      detachSurface = attached.attachSurface();
      unsubController = attached.subscribe(emit);
    }
    if (notifyOnChange) {
      emit();
    }
    return attached;
  }

  const unsubSource =
    typeof options.subscribeController === "function"
      ? options.subscribeController(() => bind(true))
      : null;
  bind();

  return {
    scope: "repository",
    rows() {
      const ctrl = bind();
      return /** @type {MetabrowserObjectRecord[]} */ (ctrl ? ctrl.rows() : []);
    },
    freshness() {
      const ctrl = bind();
      if (!ctrl) {
        return "pending";
      }
      const m = ctrl.model();
      if (!m.hasIssuesEnabled) {
        return "absent";
      }
      if (
        m.rows.length === 0 &&
        (m.state === "pending" || m.refreshing || (m.switching && m.operation === null))
      ) {
        return "pending";
      }
      if (m.state === "absent") {
        return "absent";
      }
      return m.state === "stale" || m.refreshing ? "stale" : "current";
    },
    more() {
      return bind()?.reachedEnd() ?? Promise.resolve();
    },
    refresh() {
      return bind()?.refresh() ?? Promise.resolve();
    },
    subscribe(listener) {
      bind();
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    pause() {
      if (paused || released) {
        return;
      }
      paused = true;
      unsubController?.();
      detachSurface?.();
      unsubController = null;
      detachSurface = null;
      attached = null;
    },
    resume() {
      if (!paused || released) {
        return;
      }
      paused = false;
      bind(false);
    },
    release() {
      if (released) {
        return;
      }
      released = true;
      unsubSource?.();
      unsubController?.();
      detachSurface?.();
      unsubController = null;
      detachSurface = null;
      attached = null;
      listeners.clear();
    },
  };
}

/** @type {WeakSet<MetabrowserObjectsApi>} */
const registeredIssueStores = new WeakSet();

/**
 * Register the `issue` object type, the `issues` collection, and the
 * `("issue", "wide-row")` view on `mb.objects`. Safe to call multiple times.
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function registerIssueObjects(mb) {
  const objects = mb.objects;
  if (!objects || registeredIssueStores.has(objects)) {
    return;
  }
  registeredIssueStores.add(objects);

  objects.registerType("issue", {
    scope: "repository",
    normalize: normalizeIssueObject,
  });

  objects.registerCollection("issues", (ref) => {
    const rawState = ref.params?.state;
    if (rawState !== undefined && (typeof rawState !== "string" || !VALID_FILTERS.has(rawState))) {
      throw new TypeError(`issues collection: invalid state ${String(rawState)}`);
    }
    return createIssuesCollectionSource(() => getActiveIssuesPanel()?.controller ?? null, {
      subscribeController: (onChange) => subscribeActiveIssuesPanel(() => onChange()),
    });
  });

  objects.registerView("issue", "wide-row", {
    describe: (obj, ctx) => describeIssueWideRow(obj, { density: ctx.density }),
    paint: (frame, initial) =>
      paintIssueWideRow(frame, /** @type {IssueWideRowDescription} */ (initial), mb),
  });
}

/**
 * Sync `/issues` browser URL when filters/sort/density change on the `/issues` page.
 *
 * @param {import("./github-list-chrome.js").ListQueryState} query
 */
function syncIssuesLocation(query) {
  try {
    const loc = typeof window !== "undefined" ? window.location : null;
    const hist = typeof window !== "undefined" ? window.history : null;
    if (!loc || !hist || typeof hist.pushState !== "function" || loc.pathname !== "/issues") {
      return;
    }
    const nextHref = formatListPageHref("issue", query);
    const currentHref = `${loc.pathname}${loc.search ?? ""}`;
    if (currentHref !== nextHref) {
      hist.pushState(null, "", nextHref);
      window.MetabrowserShell?.rememberMainTabAddress?.();
    }
  } catch {
    // Ignore history writes in non-browser harnesses.
  }
}

/**
 * Mount the `/issues` wide-row collection page in *container*.
 *
 * Shares the Issues sidebar panel's live `createIssuesController` for unfiltered default-sort
 * queries (matching `pulls-page.js`), so switching between Pulls, Issues, Files, and Commits
 * paints cached issues, tab tallies, and toolbar facets immediately from memory with zero
 * redundant refetch or layout shift. Custom search, facet filters, or non-default sort run on
 * a page-owned controller so filtering `/issues` never mutates the sidebar Issues panel.
 *
 * @param {HTMLElement} container
 * @param {Record<string, any>} _ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountIssuesPage(container, _ctx, mb) {
  registerIssueObjects(mb);

  const doc = container.ownerDocument;
  const listening = new AbortController();
  const { signal } = listening;
  let sessionAbort = new AbortController();
  const ISSUE_HOVER_PREFETCH_MS = 60;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let hoverPrefetchTimer = null;
  let topWarmKey = "";
  /** @type {(() => void) | null} */
  let cancelTopWarmup = null;

  const warmup = /** @type {{
    registerWarmup?: (
      tier: "T1" | "T2" | "T3",
      id: string,
      fn: (ctx: {signal: AbortSignal, generation: number}) => void | Promise<unknown>,
      options?: {priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number},
    ) => () => void,
    pauseForNavigation?: (reason?: string) => number,
    resumeWhenIdle?: () => void,
    generation?: () => number,
    cancelScope?: (scope: string) => void,
  } | null | undefined} */ (/** @type {any} */ (mb)?.warmup);
  const mountWarmupGen = warmup?.generation?.();
  /** @param {number | undefined} pauseGen */
  const resumeWarmupIfCurrent = (pauseGen) => {
    if (
      typeof warmup?.resumeWhenIdle === "function" &&
      (pauseGen === undefined ||
        typeof warmup?.generation !== "function" ||
        warmup.generation() === pauseGen)
    ) {
      warmup.resumeWhenIdle();
    }
  };

  const unsubSavedWarm = mb.savedGitHubData?.subscribe(() => {
    issueKeep.clear();
    topWarmKey = "";
    cancelTopWarmup?.();
    cancelTopWarmup = null;
  });

  function clearHoverPrefetch() {
    if (hoverPrefetchTimer !== null) {
      clearTimeout(hoverPrefetchTimer);
      hoverPrefetchTimer = null;
    }
  }

  /** @param {EventTarget | null} target */
  function issueNumberFromTarget(target) {
    if (!(target instanceof Element)) {
      return null;
    }
    const item = target.closest(".mb-object-item[data-object-id], [data-issue-number]");
    if (!item) {
      return null;
    }
    const raw = item.getAttribute("data-object-id") ?? item.getAttribute("data-issue-number");
    const num = Number(raw);
    return Number.isSafeInteger(num) && num >= 1 ? num : null;
  }

  /** @param {number[]} ordered */
  function schedulePageIssuesWarmup(ordered) {
    if (suspended || stopped || disposed) {
      return;
    }
    /** @type {number[]} */
    const topNums = [];
    for (const num of ordered) {
      if (Number.isSafeInteger(num) && num >= 1 && !topNums.includes(num)) {
        topNums.push(num);
        if (topNums.length >= ISSUE_PREFETCH_TOP_ROWS) {
          break;
        }
      }
    }
    if (topNums.length === 0) {
      return;
    }
    const key = topNums.join(",");
    if (key === topWarmKey) {
      return;
    }
    topWarmKey = key;
    cancelTopWarmup?.();
    cancelTopWarmup = null;

    const run = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      for (const num of topNums) {
        if (suspended || stopped || disposed || warmSignal?.aborted) {
          return;
        }
        await prefetchIssueBundle(num, mb, warmSignal ?? sessionAbort.signal);
      }
    };

    if (typeof warmup?.registerWarmup === "function") {
      cancelTopWarmup = warmup.registerWarmup(
        "T2",
        "issues-page:top-rows",
        ({ signal: s }) => run(s),
        { scope: "page:issues" },
      );
    } else if (typeof mb.whenIdle === "function") {
      const ac = new AbortController();
      const cancelIdle = mb.whenIdle(
        () => {
          void run(ac.signal);
        },
        { timeout: 2000 },
      );
      cancelTopWarmup = () => {
        ac.abort();
        cancelIdle();
      };
    }
  }
  const scrollRoot =
    /** @type {HTMLElement | null} */ (container.closest?.("#preview-pane")) ?? container;
  const shell = createListPageShell(container, doc, {
    entity: "issue",
    mb,
    signal,
    scroller: scrollRoot,
    onLoadMore() {
      if (suspended || stopped || disposed) {
        return;
      }
      void currentController()?.reachedEnd();
    },
  });
  const { root, headerHost, toolbarHost, statusHost, advisoryEl, listHost } = shell;

  let suspended = false;
  let stopped = false;
  let disposed = false;
  let issuesDisabled = false;
  let agedIn = Math.floor(Date.now() / AGE_RETELL_MS);

  let pageQuery = parseListQueryFromSearch(
    "issue",
    typeof window !== "undefined" && typeof window.location?.search === "string"
      ? window.location.search
      : "",
  );
  root.dataset.density = pageQuery.density;

  const isCheckout =
    _ctx?.checkout === true ||
    (typeof mb.sourceKind === "function" && mb.sourceKind() === "filesystem") ||
    Boolean(typeof window !== "undefined" && window.METABROWSER_SOURCE_CHECKOUT);

  /**
   * Build a page-owned controller (used either as standalone fallback when the Issues sidebar
   * panel has not mounted, or for custom search/facet/sort queries beside the sidebar panel).
   *
   * @param {import("./github-list-chrome.js").ListQueryState} query
   */
  function makeOwnedController(query) {
    const ctrl = createIssuesController(
      {
        objects: mb.objects ?? null,
        savedData: mb.savedGitHubData ?? null,
        request: issuesRequest(mb, signal),
        schedule: (fn, delayMs) => window.setTimeout(fn, delayMs),
        cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
        now: () => Date.now(),
        isVisible: () => !suspended && document.visibilityState === "visible",
        isOnline: () =>
          window.navigator?.onLine !== false &&
          /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
        formatInteger: (value) =>
          typeof mb.formatInteger === "function" ? mb.formatInteger(value) : String(value),
        onFilterChanged: () => syncIssuesLocation(pageQuery),
        onIssuesDisabled: () => {
          issuesDisabled = true;
          syncChrome();
          listHandle?.sync();
        },
      },
      { query, checkout: isCheckout },
    );
    ctrl.start({ shown: true });
    return ctrl;
  }

  /** @type {import("./issues-panel.js").ActiveIssuesSession | null} */
  let activeSession = getActiveIssuesPanel();
  /** @type {ReturnType<typeof createIssuesController> | null} */
  let standalone = null;
  /** @type {ReturnType<typeof createIssuesController> | null} */
  let filteredController = null;
  /** @type {(() => void) | null} */
  let unsubPendingPanel = null;

  if (activeSession === null) {
    standalone = makeOwnedController(pageQuery);
  } else {
    activeSession.ensureStarted?.();
    if (activeSession.controller.query().state !== pageQuery.state) {
      activeSession.controller.setFilter(pageQuery.state, { fromAddress: true });
    }
    if (hasCustomServerQuery("issue", pageQuery)) {
      filteredController = makeOwnedController(pageQuery);
    }
  }

  const baseController = () => activeSession?.controller ?? standalone;
  const currentController = () => filteredController ?? baseController();

  /** @type {Set<() => void>} */
  const controllerChangeListeners = new Set();
  const notifyControllerChanged = () => {
    for (const listener of [...controllerChangeListeners]) {
      listener();
    }
  };

  // Register `"page"` (never `"issues"`, which belongs exclusively to the sidebar panel)
  // so leaving `/issues` never deletes the sidebar tab's Refresh handler. When sharing
  // `activeSession.controller`, the sidebar panel's `"issues"` part already refreshes it,
  // so `"page"` only refreshes page-owned (`standalone` or `filteredController`) instances.
  let releaseRefresh = () => {};
  let releaseHealth = () => {};
  function registerPageRefresh() {
    releaseRefresh();
    releaseRefresh = mb.objects
      ? mb.objects.registerRefreshPart("page", () => {
          if (suspended || stopped || disposed) {
            return Promise.resolve();
          }
          const ctrl = currentController();
          if (ctrl === null || ctrl === activeSession?.controller) {
            return Promise.resolve();
          }
          return ctrl.refresh();
        })
      : () => {};
    releaseHealth();
    // Register under `"github-issues-page"` (never `"github-issues"`, which belongs to the
    // sidebar panel) so leaving `/issues` never deletes the sidebar tab's health provider.
    releaseHealth =
      mb.objects?.registerHealthProvider?.("github-issues-page", () => {
        const ctrl = currentController();
        if (!ctrl || ctrl === activeSession?.controller) {
          return null;
        }
        const snapshot = ctrl.health();
        return snapshot ? { ...snapshot, id: "github-issues-page" } : null;
      }) ?? (() => {});
  }
  registerPageRefresh();

  const operationalStatus =
    typeof mb.mountOperationalStatus === "function"
      ? mb.mountOperationalStatus(statusHost, {
          scope: "issues.page",
          activate: () => {
            if (suspended || stopped || disposed) {
              return;
            }
            void currentController()?.retry();
          },
          restoreFocus() {
            root.focus?.({ preventScroll: true });
          },
        })
      : null;

  /** @type {string | null} */
  let repoName = null;
  const repoCtx = window.METABROWSER_REPOSITORY_CONTEXT;
  if (repoCtx && typeof repoCtx.owner === "string" && typeof repoCtx.name === "string") {
    repoName = `${repoCtx.owner}/${repoCtx.name}`;
  }

  /** @type {MetabrowserViewHeaderFrameHandle | null} */
  let headerFrame = null;
  /** @type {ReturnType<typeof createListStateTabs> | null} */
  let filterTabs = null;
  /** @type {(MetabrowserObjectListHandle & {suspend?: () => void, resume?: () => void}) | null} */
  let listHandle = null;
  /** @type {string | null} */
  let lastHeaderLineKey = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let unsubBase = null;

  const toolbar = mountListToolbar(toolbarHost, {
    entity: "issue",
    query: pageQuery,
    facets: baseController()?.model().facets ?? {},
    mb,
    onChange(nextQuery) {
      applyIssuesQuery(nextQuery);
    },
  });

  function retellAges() {
    if (suspended || stopped || disposed || typeof mb.retellAge !== "function") {
      return;
    }
    const minute = Math.floor(Date.now() / AGE_RETELL_MS);
    if (minute === agedIn) {
      return;
    }
    agedIn = minute;
    /** @type {Element[]} */
    const stack = [listHost];
    while (stack.length > 0) {
      const node = stack.pop();
      if (!node) {
        continue;
      }
      const rawAt =
        /** @type {HTMLElement} */ (node).dataset?.ageAt ?? node.getAttribute?.("data-age-at");
      if (typeof rawAt === "string" && rawAt.length > 0) {
        const epoch = Number(rawAt);
        if (Number.isFinite(epoch)) {
          mb.retellAge(node, epoch);
        }
      }
      for (const child of node.childNodes ?? []) {
        if (child && typeof child === "object" && "getAttribute" in child) {
          stack.push(/** @type {Element} */ (child));
        }
      }
    }
  }

  /** @param {string | null} name */
  function repoEyebrowHtml(name) {
    return name
      ? `<span class="file-header-path folder-breadcrumb"><a class="folder-crumb folder-crumb-root" href="/view/"><bdi>${mb.escapeHtml(name)}</bdi></a></span>`
      : "";
  }

  headerHost.addEventListener(
    "click",
    (event) => {
      const target =
        event.target instanceof Element
          ? event.target.closest('a.folder-crumb[href="/view/"]')
          : null;
      if (!target || !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      if (typeof mb.navigation?.open === "function") {
        void mb.navigation.open({ path: "" });
      } else {
        window.location.assign("/view/");
      }
    },
    { signal },
  );

  /** @param {{cancelSearch?: boolean}} [opts] */
  function syncChrome(opts = {}) {
    if (suspended || stopped || disposed) {
      return;
    }
    const cancelSearch = opts.cancelSearch === true;
    const ctrl = currentController();
    if (!ctrl) {
      if (issuesDisabled) {
        operationalStatus?.update(null);
        advisoryEl.textContent = "";
        advisoryEl.hidden = true;
        shell.syncLoadMore(false, false);
        if (headerFrame !== null) {
          const line = {
            entity: /** @type {const} */ ("issue"),
            count: null,
            refreshing: false,
            replacing: false,
          };
          const lineKey = JSON.stringify(line);
          if (lineKey !== lastHeaderLineKey) {
            lastHeaderLineKey = lineKey;
            renderListHeaderLine(headerFrame.slots.line, line, mb, doc);
          }
        }
        filterTabs?.sync(pageQuery.state, null);
        toolbar.sync(pageQuery, undefined, { cancelSearch });
      }
      return;
    }
    const model = ctrl.model();
    const baseModel = filteredController !== null ? (baseController()?.model() ?? null) : null;
    if (filteredController === null && pageQuery.state !== model.query.state) {
      pageQuery = {
        ...pageQuery,
        state: model.query.state,
        substate: null,
      };
    }
    const effectiveFacets =
      model.facets && Object.keys(model.facets).length > 0
        ? model.facets
        : (baseModel?.facets ?? model.facets);
    const effectiveFilterTotals = model.filterTotals ?? baseModel?.filterTotals ?? null;

    operationalStatus?.update(model.operation);
    advisoryEl.textContent = model.advisory ?? "";
    advisoryEl.hidden = model.advisory === null;
    toolbar.sync(pageQuery, effectiveFacets, { cancelSearch });
    root.dataset.density = pageQuery.density;

    const repo = repositoryName(model.source ?? baseModel?.source ?? null);
    if (repo !== null) {
      repoName = repo;
    }
    if (headerFrame !== null) {
      headerFrame.update({ eyebrowHtml: repoEyebrowHtml(repoName) });
      const hasFilters = hasActiveListFilters("issue", pageQuery);
      const count =
        hasFilters && model.state !== "absent"
          ? formatMatchingCountParts("issue", model.matched, model.whole, mb)
          : null;
      const line = {
        entity: /** @type {const} */ ("issue"),
        count,
        refreshing: model.refreshing,
        replacing: false,
      };
      const lineKey = JSON.stringify(line);
      if (lineKey !== lastHeaderLineKey) {
        lastHeaderLineKey = lineKey;
        renderListHeaderLine(headerFrame.slots.line, line, mb, doc);
      }
      filterTabs?.sync(pageQuery.state, effectiveFilterTotals);
    }

    const readyCanLoadMore = listHandle !== null && model.canLoadMore;
    shell.syncLoadMore(
      readyCanLoadMore,
      model.loadingMore,
      readyCanLoadMore ? model.readError : null,
    );
    retellAges();
    if (model.rows.length > 0) {
      queuePagePrefetch(model.rows);
    }
  }

  /** @param {{sync?: boolean}} [opts] */
  function bindController(opts = {}) {
    unsubController?.();
    unsubBase?.();
    detachSurface?.();
    unsubController = null;
    unsubBase = null;
    detachSurface = null;
    const ctrl = currentController();
    if (ctrl !== null) {
      detachSurface = ctrl.attachSurface();
      unsubController = ctrl.subscribe(syncChrome);
    }
    const base = baseController();
    if (base !== null && base !== ctrl) {
      unsubBase = base.subscribe(syncChrome);
    }
    if (opts.sync !== false) {
      syncChrome();
    }
  }

  /**
   * @param {import("./github-list-chrome.js").ListQueryState} nextQuery
   * @param {{fromAddress?: boolean, cancelSearch?: boolean}} [opts]
   */
  function applyIssuesQuery(nextQuery, opts = {}) {
    if (suspended || stopped || disposed) {
      return;
    }
    const prevState = pageQuery.state;
    const cleaned = {
      ...nextQuery,
      labels: [...nextQuery.labels],
      substate:
        nextQuery.state !== prevState && nextQuery.substate === pageQuery.substate
          ? null
          : nextQuery.substate,
    };
    pageQuery = cleaned;
    root.dataset.density = pageQuery.density;
    listHandle?.setDensity?.(pageQuery.density === "compact" ? "compact" : "default");
    if (!opts.fromAddress) {
      syncIssuesLocation(pageQuery);
    }
    if (opts.fromAddress === true || opts.cancelSearch === true) {
      toolbar.sync(pageQuery, undefined, { cancelSearch: true });
    }

    if (activeSession !== null) {
      // Keep `url.state === page.state === sidebar.state` even when a filtered controller is active.
      if (activeSession.controller.query().state !== pageQuery.state) {
        activeSession.controller.setFilter(pageQuery.state, { fromAddress: true });
      }
      if (hasCustomServerQuery("issue", pageQuery)) {
        if (filteredController === null) {
          filteredController = makeOwnedController(pageQuery);
          bindController();
          notifyControllerChanged();
        } else {
          filteredController.setQuery(pageQuery, { fromAddress: true });
        }
      } else {
        const prevFiltered = filteredController;
        if (prevFiltered !== null) {
          prevFiltered.dispose();
          filteredController = null;
          bindController();
          notifyControllerChanged();
        }
      }
    } else if (standalone !== null) {
      standalone.setQuery(pageQuery, { fromAddress: true });
    }
    syncChrome();
    listHandle?.sync();
  }

  /**
   * Queue visible-first speculative prefetch for `/issues` rows in view plus top rows.
   *
   * @param {ReadonlyArray<Record<string, any>>} rows
   */
  function queuePagePrefetch(rows) {
    /** @type {number[]} */
    const ordered = [];
    const rootRect =
      typeof scrollRoot?.getBoundingClientRect === "function"
        ? scrollRoot.getBoundingClientRect()
        : null;
    if (rootRect && rootRect.height > 0 && typeof listHost.querySelectorAll === "function") {
      for (const numEl of listHost.querySelectorAll(".github-issue-wide-number")) {
        if (typeof numEl.getBoundingClientRect !== "function") {
          continue;
        }
        const rect = numEl.getBoundingClientRect();
        if (rect.bottom >= rootRect.top && rect.top <= rootRect.bottom) {
          const parsed = Number.parseInt(String(numEl.textContent ?? "").replace(/^#/, ""), 10);
          if (Number.isSafeInteger(parsed) && parsed >= 1) {
            ordered.push(parsed);
          }
        }
      }
    }
    for (const row of rows.slice(0, ISSUE_PREFETCH_TOP_ROWS)) {
      if (typeof row?.number === "number") {
        ordered.push(row.number);
      }
    }
    currentController()?.prefetchVisible(ordered);
    schedulePageIssuesWarmup(ordered);
  }

  /**
   * Reconcile page ownership with the current Issues sidebar panel (on live change or resume).
   *
   * @param {import("./issues-panel.js").ActiveIssuesSession | null} nextPanel
   * @param {{rebind?: boolean}} [opts]
   */
  function applyActivePanel(nextPanel, opts = {}) {
    const rebind = opts.rebind !== false;
    unsubPendingPanel?.();
    unsubPendingPanel = null;
    if (nextPanel !== null && standalone !== null) {
      /** @param {boolean} shouldRebind */
      const handoff = (shouldRebind) => {
        if (suspended || stopped || disposed || standalone === null) {
          return;
        }
        issuesDisabled = false;
        const prevStandalone = standalone;
        standalone = null;
        activeSession = nextPanel;
        if (nextPanel.controller.query().state !== pageQuery.state) {
          nextPanel.controller.setFilter(pageQuery.state, { fromAddress: true });
        }
        if (hasCustomServerQuery("issue", pageQuery)) {
          filteredController = prevStandalone;
        } else {
          prevStandalone.dispose();
        }
        if (shouldRebind) {
          bindController();
          notifyControllerChanged();
          listHandle?.sync();
        }
      };
      nextPanel.ensureStarted?.();
      const standaloneHasData =
        standalone.model().state !== "pending" || standalone.model().rows.length > 0;
      const nextReady =
        nextPanel.controller.model().state !== "pending" ||
        nextPanel.controller.model().rows.length > 0;
      if (!standaloneHasData || nextReady) {
        handoff(rebind);
      } else {
        unsubPendingPanel = nextPanel.controller.subscribe(() => {
          const m = nextPanel.controller.model();
          if (m.state !== "pending" || m.rows.length > 0) {
            unsubPendingPanel?.();
            unsubPendingPanel = null;
            handoff(true);
          }
        });
      }
    } else if (nextPanel !== null && nextPanel !== activeSession) {
      issuesDisabled = false;
      activeSession = nextPanel;
      nextPanel.ensureStarted?.();
      if (nextPanel.controller.query().state !== pageQuery.state) {
        nextPanel.controller.setFilter(pageQuery.state, { fromAddress: true });
      }
      if (rebind) {
        bindController();
        notifyControllerChanged();
        listHandle?.sync();
      }
    } else if (nextPanel === null && activeSession !== null) {
      const prevDisabled = activeSession.controller.model().hasIssuesEnabled === false;
      activeSession = null;
      if (prevDisabled) {
        issuesDisabled = true;
        filteredController?.dispose();
        filteredController = null;
      } else if (filteredController !== null) {
        standalone = filteredController;
        filteredController = null;
      } else {
        standalone = makeOwnedController(pageQuery);
      }
      if (rebind) {
        bindController();
        notifyControllerChanged();
        listHandle?.sync();
      }
    }
  }

  const unsubActivePanel = subscribeActiveIssuesPanel((next) => {
    if (suspended || stopped || disposed) {
      return;
    }
    applyActivePanel(next);
  });

  /** @type {ReturnType<typeof window.setInterval> | null} */
  let ageTimer = null;

  function clearAgeTimer() {
    if (ageTimer !== null && typeof window !== "undefined") {
      window.clearInterval(ageTimer);
      ageTimer = null;
    }
  }

  function startAgeTimer() {
    clearAgeTimer();
    if (typeof window !== "undefined" && typeof window.setInterval === "function") {
      ageTimer = window.setInterval(retellAges, AGE_RETELL_MS);
    }
  }

  function attachSessionListeners() {
    const sessionSignal = sessionAbort.signal;
    document.addEventListener(
      "visibilitychange",
      () => {
        if (suspended || stopped || disposed) {
          return;
        }
        if (standalone !== null) {
          standalone.onVisibility();
        }
        if (filteredController !== null) {
          filteredController.onVisibility();
        }
      },
      { signal: sessionSignal },
    );
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      const onConnectivity = () => {
        if (suspended || stopped || disposed) {
          return;
        }
        if (standalone !== null) {
          standalone.onConnectivityChange();
        }
        if (filteredController !== null) {
          filteredController.onConnectivityChange();
        }
      };
      window.addEventListener("online", onConnectivity, { signal: sessionSignal });
      window.addEventListener("offline", onConnectivity, { signal: sessionSignal });
      window.addEventListener("metabrowser:connectivity", onConnectivity, {
        signal: sessionSignal,
      });
      window.addEventListener(
        "popstate",
        () => {
          if (suspended || stopped || disposed || window.location.pathname !== "/issues") {
            return;
          }
          const nextQuery = parseListQueryFromSearch("issue", window.location.search);
          applyIssuesQuery(nextQuery, { fromAddress: true });
        },
        { signal: sessionSignal },
      );
    }
    if (scrollRoot && typeof scrollRoot.addEventListener === "function") {
      scrollRoot.addEventListener(
        "scroll",
        () => {
          if (!suspended && !stopped && !disposed) {
            const rows = currentController()?.rows() ?? [];
            if (rows.length > 0) {
              queuePagePrefetch(rows);
            }
          }
        },
        { passive: true, signal: sessionSignal },
      );
    }
    if (typeof listHost.addEventListener === "function") {
      listHost.addEventListener(
        "pointerdown",
        (event) => {
          if (suspended || stopped || disposed) {
            return;
          }
          const num = issueNumberFromTarget(event.target);
          if (num === null) {
            return;
          }
          clearHoverPrefetch();
          void prefetchIssueBundle(num, mb, sessionSignal);
          warmup?.pauseForNavigation?.("issues-page-row-intent");
        },
        { passive: true, signal: sessionSignal },
      );
      listHost.addEventListener(
        "pointerover",
        (event) => {
          if (suspended || stopped || disposed) {
            return;
          }
          const num = issueNumberFromTarget(event.target);
          if (num === null) {
            return;
          }
          clearHoverPrefetch();
          hoverPrefetchTimer = setTimeout(() => {
            hoverPrefetchTimer = null;
            if (!suspended && !stopped && !disposed) {
              void prefetchIssueBundle(num, mb, sessionSignal);
            }
          }, ISSUE_HOVER_PREFETCH_MS);
        },
        { passive: true, signal: sessionSignal },
      );
      listHost.addEventListener("pointerout", clearHoverPrefetch, {
        passive: true,
        signal: sessionSignal,
      });
    }
  }

  attachSessionListeners();
  bindController();
  startAgeTimer();

  const iconHtml = issueStateIcon("open", { named: false }).outerHTML ?? "";
  const headerReady =
    typeof mb.mountViewHeaderFrame === "function"
      ? mb
          .mountViewHeaderFrame(headerHost, {
            eyebrowHtml: repoEyebrowHtml(repoName),
            iconHtml,
            title: "Issues",
            lineHtml: "",
            tabsHtml: " ",
            counterpart: true,
          })
          .then((frame) => {
            if (stopped || disposed) {
              frame.dispose();
              return;
            }
            headerFrame = frame;
            lastHeaderLineKey = null;
            if (frame.slots.tabs !== null) {
              filterTabs = createListStateTabs(
                doc,
                (nextState) => {
                  applyIssuesQuery({
                    ...pageQuery,
                    state: nextState,
                    substate: nextState !== pageQuery.state ? null : pageQuery.substate,
                  });
                },
                mb,
                "data-issues-filter",
              );
              frame.slots.tabs.replaceChildren(...filterTabs.nodes);
            }
            if (typeof mb.mountCounterpart === "function") {
              void mb.mountCounterpart(frame.slots.end, "/issues");
            }
            if (!suspended) {
              syncChrome();
            }
          })
          .catch((error) => {
            console.error("Failed to mount /issues header frame", error);
          })
      : Promise.resolve();

  const collectionSource = createIssuesCollectionSource(currentController, {
    subscribeController: (onChange) => {
      controllerChangeListeners.add(onChange);
      return () => {
        controllerChangeListeners.delete(onChange);
      };
    },
  });
  const collectionHandle = /** @type {MetabrowserCollectionHandle} */ (
    Object.freeze({
      ref: { name: "issues" },
      rows: () => collectionSource.rows(),
      freshness: () => (issuesDisabled ? "absent" : collectionSource.freshness()),
      more: () => collectionSource.more?.() ?? Promise.resolve(),
      refresh: () => collectionSource.refresh?.() ?? Promise.resolve(),
      subscribe: (/** @type {() => void} */ listener) => collectionSource.subscribe(listener),
      release: () => collectionSource.release?.(),
    })
  );

  const listReady =
    mb.objects && typeof mb.objects.mountList === "function"
      ? mb.objects
          .mountList(listHost, {
            collection: collectionHandle,
            shape: "wide-row",
            density: pageQuery.density === "compact" ? "compact" : "default",
            activation: "enter",
            windowed: true,
            scrollRoot,
            ariaLabel: "Issues",
            emptyText: "No issues match this filter.",
            renderEmpty(emptyContainer) {
              const model = currentController()?.model();
              if (issuesDisabled || model?.hasIssuesEnabled === false) {
                const empty = describeListEmptyState("issue", {
                  state: pageQuery.state,
                  hasIssuesEnabled: false,
                });
                renderListPageEmpty(emptyContainer, doc, {
                  text: empty.text,
                  canClearFilters: false,
                });
                return;
              }
              if (
                !model ||
                model.state === "pending" ||
                model.refreshing ||
                (model.operation !== null && !model.empty.canClearFilters)
              ) {
                emptyContainer.replaceChildren();
                return;
              }
              renderListPageEmpty(emptyContainer, doc, {
                text: model.empty.text,
                canClearFilters: model.empty.canClearFilters,
                onClearFilters() {
                  const defaults = defaultListQuery("issue");
                  applyIssuesQuery(
                    {
                      ...defaults,
                      state: pageQuery.state,
                      density: pageQuery.density,
                    },
                    { cancelSearch: true },
                  );
                },
              });
            },
            onActivate(object) {
              if (suspended || stopped || disposed) {
                return;
              }
              warmup?.pauseForNavigation?.("issues-page-row-open");
              const number =
                typeof object.number === "number" && Number.isInteger(object.number)
                  ? object.number
                  : null;
              if (number === null || number <= 0) {
                return;
              }
              const href = safeIssueHref(object.href, number);
              const hasIssueView =
                typeof mb.getRegisteredView === "function"
                  ? mb.getRegisteredView("issue", "issue") !== null
                  : true;
              if (!hasIssueView) {
                const repo = repositoryName(currentController()?.source() ?? null);
                if (
                  repo !== null &&
                  typeof window !== "undefined" &&
                  typeof window.open === "function"
                ) {
                  window.open(
                    `https://github.com/${repo}/issues/${number}`,
                    "_blank",
                    "noopener,noreferrer",
                  );
                  return;
                }
              }
              if (mb.navigation?.openRoute?.(href) === true) {
                return;
              }
              window.location.assign(href);
            },
          })
          .then((handle) => {
            if (stopped || disposed) {
              handle.dispose();
              return;
            }
            listHandle = handle;
            handle.setDensity?.(pageQuery.density === "compact" ? "compact" : "default");
            if (suspended) {
              listHandle.suspend?.();
            } else {
              syncChrome();
            }
          })
          .catch((error) => {
            console.error("Failed to mount /issues object list", error);
          })
      : Promise.resolve();

  const ready = Promise.all([headerReady, listReady]).then(() => {
    if (!suspended && !stopped && !disposed) {
      resumeWarmupIfCurrent(mountWarmupGen);
    }
  });

  /** Whether `window.location.search` differs from the retained `pageQuery`. */
  function queryChanged() {
    if (typeof window === "undefined") {
      return false;
    }
    const nextQuery = parseListQueryFromSearch("issue", window.location?.search ?? "");
    return JSON.stringify(nextQuery) !== JSON.stringify(pageQuery);
  }

  /** Pause active listeners, timers, and refresh parts while retaining rendered DOM and query state. */
  function suspend() {
    if (suspended || disposed) {
      return;
    }
    suspended = true;
    sessionAbort.abort();
    clearHoverPrefetch();
    cancelTopWarmup?.();
    cancelTopWarmup = null;
    topWarmKey = "";
    warmup?.cancelScope?.("page:issues");
    clearAgeTimer();
    toolbar.suspend();
    releaseRefresh();
    releaseRefresh = () => {};
    releaseHealth();
    releaseHealth = () => {};
    unsubPendingPanel?.();
    unsubPendingPanel = null;
    unsubController?.();
    unsubController = null;
    unsubBase?.();
    unsubBase = null;
    detachSurface?.();
    detachSurface = null;
    collectionSource.pause();
    listHandle?.suspend?.();
    standalone?.setShown(false);
    filteredController?.setShown(false);
    standalone?.onVisibility();
    filteredController?.onVisibility();
  }

  /**
   * Resume a retained `/issues` surface, reconciling URL query params against `pageQuery`.
   *
   * @param {Record<string, unknown>} [_resumeCtx]
   */
  function resume(_resumeCtx) {
    if (!suspended || stopped || disposed) {
      return;
    }
    suspended = false;
    sessionAbort = new AbortController();
    startAgeTimer();
    registerPageRefresh();
    toolbar.resume();
    applyActivePanel(getActiveIssuesPanel(), { rebind: false });
    const nextQuery = parseListQueryFromSearch(
      "issue",
      typeof window !== "undefined" && typeof window.location?.search === "string"
        ? window.location.search
        : "",
    );
    const changed = JSON.stringify(nextQuery) !== JSON.stringify(pageQuery);
    collectionSource.resume();
    listHandle?.resume?.();
    attachSessionListeners();
    bindController({ sync: !changed });
    if (changed) {
      applyIssuesQuery(nextQuery, { fromAddress: true });
      if (scrollRoot) {
        scrollRoot.scrollTop = 0;
      }
      standalone?.setShown(true);
      filteredController?.setShown(true);
    } else {
      standalone?.setShown(true);
      filteredController?.setShown(true);
      if (activeSession !== null && activeSession.controller.query().state !== pageQuery.state) {
        applyIssuesQuery(nextQuery, { fromAddress: true });
      } else {
        toolbar.sync(pageQuery, undefined, { cancelSearch: true });
        retellAges();
        listHandle?.sync();
        const rows = currentController()?.rows() ?? [];
        if (rows.length > 0) {
          queuePagePrefetch(rows);
        }
      }
    }
  }

  /** Stop live work and listeners while leaving the rendered DOM intact for staged handoff. */
  function cancelPending() {
    if (stopped) {
      return;
    }
    suspend();
    stopped = true;
    unsubSavedWarm?.();
    sessionAbort.abort();
    clearAgeTimer();
    listening.abort();
    toolbar.cancelPending();
    releaseRefresh();
    releaseRefresh = () => {};
    releaseHealth();
    releaseHealth = () => {};
    unsubActivePanel();
    unsubPendingPanel?.();
    unsubPendingPanel = null;
    unsubController?.();
    unsubController = null;
    unsubBase?.();
    unsubBase = null;
    detachSurface?.();
    detachSurface = null;
    collectionSource.release?.();
    filteredController?.dispose();
    filteredController = null;
    standalone?.dispose();
    standalone = null;
    controllerChangeListeners.clear();
  }

  return Object.freeze({
    ready,
    queryChanged,
    suspend,
    resume,
    /** Sync sidebar Open/Closed/All toggle into the mounted `/issues` query without dropping filters. */
    applyStateFromSidebar(/** @type {string} */ state) {
      if (suspended || stopped || disposed || !VALID_FILTERS.has(state)) {
        return false;
      }
      const nextState = /** @type {import("./github-list-chrome.js").ListStateFilter} */ (state);
      applyIssuesQuery({
        ...pageQuery,
        state: nextState,
        substate: nextState !== pageQuery.state ? null : pageQuery.substate,
      });
      return true;
    },
    activate() {
      if (suspended || stopped || disposed) {
        return;
      }
      if (typeof window !== "undefined" && window.location?.pathname === "/issues") {
        const nextQuery = parseListQueryFromSearch("issue", window.location.search ?? "");
        if (JSON.stringify(nextQuery) !== JSON.stringify(pageQuery)) {
          applyIssuesQuery(nextQuery, { fromAddress: true });
        } else {
          toolbar.sync(pageQuery, undefined, { cancelSearch: true });
        }
      }
      listHandle?.sync();
      const rows = currentController()?.rows() ?? [];
      if (rows.length > 0) {
        queuePagePrefetch(rows);
      }
    },
    cancelPending,
    dispose() {
      if (disposed) {
        return;
      }
      suspend();
      disposed = true;
      cancelPending();
      filteredController?.dispose();
      filteredController = null;
      standalone?.dispose();
      standalone = null;
      toolbar.dispose();
      operationalStatus?.dispose();
      listHandle?.dispose();
      collectionSource.release?.();
      shell.dispose();
      headerFrame?.dispose();
      root.remove();
    },
  });
}

export { defaultListQuery };
