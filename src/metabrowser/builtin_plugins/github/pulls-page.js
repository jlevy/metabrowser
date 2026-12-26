// The `/pulls` wide-row page and `mb.objects` pull-request bindings (mb-tbuc).
//
// Registers the `pull-request` object type, the shared `pulls` collection, and the
// `("pull-request", "wide-row")` view (`describePullWideRow` + `paintPullWideRow`) on
// `mb.objects`. Mounted at `/pulls` inside the SDK view-header frame (`mb.mountViewHeaderFrame`)
// on `mb.objects.mountList`, sharing the Pulls tab's live controller, filter state, and
// atomic `readiness` and `changes` facet lanes so navigating between the Pulls tab and `/pulls`
// paints immediately from memory with zero duplicate polling.

import {
  createListStateTabs,
  defaultListQuery,
  describeListEmptyState,
  formatListPageHref,
  formatListQueryParams,
  hasActiveListFilters,
  hasCustomServerQuery,
  mountListToolbar,
  parseListQueryFromSearch,
  partitionRowLabels,
  renderAssigneeStack,
  renderCommentCount,
  renderMilestonePill,
} from "./github-list-chrome.js";
import { browserRequests } from "./operational-requests.js";
import { avatarUrl, labelChip, labelColorProperties, tipWhenCut } from "./pull-page.js";
import { readinessForState, readinessIcon } from "./pull-readiness.js";
import { displayState, PULL_STATES, pullStateIcon } from "./pull-state.js";
import {
  createPullsController,
  getActivePullsPanel,
  publishPullFacets,
  pullsRequest,
  repositoryName,
  subscribeActivePullsPanel,
} from "./pulls-panel.js";
import { createRowLines, PULL_FILES_SUMMARY_ROUTE } from "./row-lines.js";
import { createRowReadiness, PULL_STATUSES_ROUTE } from "./row-readiness.js";

const LABELS_ROUTE = "/api/plugin/github/labels";
const PULLS_API_ROUTE = "/api/plugin/github/pulls";
const FILTERED_WINDOW_ROWS = 100;
const VALID_STATES = new Set(["open", "draft", "merged", "closed"]);
const VALID_FILTERS = new Set(["open", "closed", "all"]);
const AGE_RETELL_MS = 60_000;
const REVIEW_DECISION_LABELS = Object.freeze({
  APPROVED: { label: "Approved", tone: "approved" },
  CHANGES_REQUESTED: { label: "Changes requested", tone: "changes" },
  REVIEW_REQUIRED: { label: "Review required", tone: "required" },
});

/**
 * @typedef {{name: string, color: string | null, description: string | null}} LabelMeta
 * @typedef {{
 *   number: number,
 *   href: string,
 *   state: import("./pull-state.js").PullState,
 *   stateLabel: string,
 *   title: string,
 *   author: {
 *     name: string,
 *     login: string | null,
 *     avatarUrl: string | null,
 *     isBot: boolean,
 *     contributorId: string | null,
 *   },
 *   headLabel: string | null,
 *   baseLabel: string | null,
 *   labels: {name: string, color: string | null, style: string | null, tip: string | null}[],
 *   assignees: Array<{name?: string | null, login?: string | null, avatar_url?: string | null}>,
 *   milestone: string | null,
 *   reviewDecision: "APPROVED" | "CHANGES_REQUESTED" | "REVIEW_REQUIRED" | null,
 *   commentsCount: number,
 *   updatedAt: string | null,
 *   changes: {
 *     files: number | null,
 *     additions: number | null,
 *     deletions: number | null,
 *     exact: boolean,
 *   } | null,
 *   readiness: import("./pull-readiness.js").ShownReadiness | null,
 *   density: "default" | "compact",
 * }} PullWideRowDescription
 */

/** @param {unknown} value */
function nonEmptyString(value) {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** Read the `?state=` filter from `window.location.search`, defaulting to `"open"`. */
function filterFromLocation() {
  try {
    const loc = typeof window !== "undefined" ? window.location : null;
    if (!loc || typeof loc.search !== "string") {
      return "open";
    }
    const state = new URLSearchParams(loc.search).get("state");
    return state !== null && VALID_FILTERS.has(state) ? state : "open";
  } catch {
    return "open";
  }
}

/**
 * Push `/pulls` or `/pulls?state=<filter>` when standalone `/pulls` changes filter.
 *
 * @param {string} state
 */
function syncLocationFilter(state) {
  if (!VALID_FILTERS.has(state)) {
    return;
  }
  try {
    const loc = typeof window !== "undefined" ? window.location : null;
    const hist = typeof window !== "undefined" ? window.history : null;
    if (!loc || !hist || typeof hist.pushState !== "function" || loc.pathname !== "/pulls") {
      return;
    }
    const nextHref = state === "open" ? "/pulls" : `/pulls?state=${state}`;
    const currentHref = `${loc.pathname}${loc.search ?? ""}`;
    if (currentHref !== nextHref) {
      hist.pushState(null, "", nextHref);
      window.MetabrowserShell?.rememberMainTabAddress?.();
    }
  } catch {
    // Ignore history updates in non-browser harnesses.
  }
}

/**
 * Strict normalizer registered for the `pull-request` object type on `mb.objects`.
 * Validates required canonical summary fields at the store boundary and freezes the shape.
 *
 * @param {unknown} raw
 * @returns {MetabrowserObjectRecord}
 */
export function normalizePullRequestObject(raw) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    throw new TypeError("pull-request object must be a plain object");
  }
  const obj = /** @type {Record<string, any>} */ (raw);
  if (typeof obj.number !== "number" || !Number.isInteger(obj.number) || obj.number <= 0) {
    throw new TypeError("pull-request requires a positive integer number");
  }
  const state = typeof obj.state === "string" ? obj.state : displayState(obj);
  if (!VALID_STATES.has(state)) {
    throw new TypeError(`pull-request has invalid state ${String(obj.state)}`);
  }
  if (!obj.base || typeof obj.base !== "object" || typeof obj.base.ref !== "string") {
    throw new TypeError("pull-request requires base.ref");
  }
  if (!obj.head || typeof obj.head !== "object" || typeof obj.head.ref !== "string") {
    throw new TypeError("pull-request requires head.ref");
  }
  if (!Array.isArray(obj.labels)) {
    throw new TypeError("pull-request requires labels array");
  }
  return /** @type {MetabrowserObjectRecord} */ (obj);
}

/**
 * Pure description of one pull request in the `wide-row` shape (`describe` of
 * `mb.objects.registerView("pull-request", "wide-row", ...)`). Runs browserlessly and is
 * pinned by `tests/golden/cli-ui-github-pulls-page.tryscript.md`.
 *
 * @param {Record<string, any>} object
 * @param {{density?: "default" | "compact", state?: {repoName?: string | null, labels?: Map<string, LabelMeta>} | null}} [ctx]
 * @returns {PullWideRowDescription}
 */
export function describePullWideRow(object, ctx = {}) {
  const state = /** @type {import("./pull-state.js").PullState} */ (
    VALID_STATES.has(object.state) ? object.state : displayState(object)
  );
  const actor = object.actor && typeof object.actor === "object" ? object.actor : null;
  const login = nonEmptyString(actor?.login);
  const name = nonEmptyString(actor?.name) ?? login ?? "ghost";
  const repoName = ctx.state?.repoName ?? null;
  const labelMap = ctx.state?.labels ?? null;

  const baseRef = nonEmptyString(object.base?.ref);
  const headRef = nonEmptyString(object.head?.ref);
  const headRepo = nonEmptyString(object.head?.repository);
  const headLabel =
    headRef === null
      ? null
      : headRepo !== null && repoName !== null && headRepo.toLowerCase() !== repoName.toLowerCase()
        ? `${headRepo}:${headRef}`
        : headRef;

  const rawLabels = Array.isArray(object.labels) ? object.labels : [];
  const labels = rawLabels.flatMap((entry) => {
    const labelName =
      typeof entry === "string"
        ? entry
        : entry && typeof entry === "object" && typeof entry.name === "string"
          ? entry.name
          : null;
    if (!labelName) {
      return [];
    }
    const known = labelMap?.get(labelName) ?? null;
    const rawColor =
      (entry && typeof entry === "object" && typeof entry.color === "string"
        ? entry.color
        : null) ??
      known?.color ??
      null;
    const color =
      rawColor !== null && /^[0-9a-fA-F]{6}$/.test(rawColor) ? rawColor.toLowerCase() : null;
    const description =
      (entry && typeof entry === "object" && typeof entry.description === "string"
        ? entry.description
        : null) ??
      known?.description ??
      null;
    return [
      {
        name: labelName,
        color,
        style: color !== null ? labelColorProperties(color) : null,
        tip: description,
      },
    ];
  });

  const headSha = nonEmptyString(object.head?.sha);
  const rawChanges = object.changes && typeof object.changes === "object" ? object.changes : null;
  const changesHead = nonEmptyString(rawChanges?.head);
  const changesMatchesHead = changesHead === null || headSha === null || changesHead === headSha;
  const changes =
    rawChanges !== null &&
    changesMatchesHead &&
    (typeof rawChanges.additions === "number" ||
      typeof rawChanges.deletions === "number" ||
      typeof rawChanges.files === "number")
      ? {
          files: typeof rawChanges.files === "number" ? rawChanges.files : null,
          additions: typeof rawChanges.additions === "number" ? rawChanges.additions : null,
          deletions: typeof rawChanges.deletions === "number" ? rawChanges.deletions : null,
          exact: rawChanges.exact !== false,
        }
      : null;

  const rawReadiness =
    object.readiness && typeof object.readiness === "object" ? object.readiness : null;
  const readinessHead = nonEmptyString(rawReadiness?.head);
  const readinessMatchesHead =
    readinessHead === null || headSha === null || readinessHead === headSha;
  const judgedLifecycle =
    rawReadiness !== null &&
    typeof rawReadiness.lifecycle === "string" &&
    VALID_STATES.has(rawReadiness.lifecycle)
      ? /** @type {import("./pull-state.js").PullState} */ (rawReadiness.lifecycle)
      : state;
  const candidateReadiness =
    rawReadiness !== null &&
    readinessMatchesHead &&
    typeof rawReadiness.verdict === "string" &&
    typeof rawReadiness.tone === "string" &&
    typeof rawReadiness.label === "string"
      ? /** @type {import("./pull-readiness.js").ShownReadiness} */ ({
          verdict: rawReadiness.verdict,
          tone: rawReadiness.tone,
          label: rawReadiness.label,
        })
      : null;
  const readiness = readinessForState(candidateReadiness, judgedLifecycle, state);

  const rawReview = nonEmptyString(object.review_decision)?.toUpperCase() ?? null;
  const reviewDecision =
    rawReview === "APPROVED" || rawReview === "CHANGES_REQUESTED" || rawReview === "REVIEW_REQUIRED"
      ? rawReview
      : null;
  const rawMilestone =
    object.milestone && typeof object.milestone === "object" ? object.milestone : null;

  return {
    number: object.number,
    href: typeof object.href === "string" ? object.href : `/pull/${object.number}`,
    state,
    stateLabel: PULL_STATES[state].label,
    title: typeof object.title === "string" ? object.title : "",
    author: {
      name,
      login,
      avatarUrl: avatarUrl(actor?.avatar_url),
      isBot: actor?.is_bot === true,
      contributorId: nonEmptyString(actor?.contributor_id),
    },
    headLabel,
    baseLabel: baseRef,
    labels,
    assignees: Array.isArray(object.assignees) ? object.assignees : [],
    milestone: nonEmptyString(rawMilestone?.title),
    reviewDecision,
    commentsCount: typeof object.comments_count === "number" ? object.comments_count : 0,
    updatedAt: typeof object.updated_at === "string" ? object.updated_at : null,
    changes,
    readiness,
    density: ctx.density === "compact" ? "compact" : "default",
  };
}

/**
 * Paint one `wide-row` pull request into `mountList`'s four slots (`lead`, `title`, `meta`,
 * `trail`). Patches in place on `update(next)` so unchanged avatar `<img>` nodes keep their
 * identity and async `changes` / `readiness` facets fill reserved slots with zero layout shift.
 *
 * @param {MetabrowserObjectRowFrame} frame
 * @param {PullWideRowDescription} initial
 * @param {MetabrowserPublicSdk | null} mb
 * @returns {{update(next: unknown): void, dispose(): void}}
 */
export function paintPullWideRow(frame, initial, mb) {
  const doc = frame.element.ownerDocument;
  const listening = new AbortController();

  const leadWrap = doc.createElement("span");
  leadWrap.className = "github-pull-wide-state";
  frame.slots.lead.replaceChildren(leadWrap);

  const numberEl = doc.createElement("span");
  numberEl.className = "github-pull-wide-number";
  const titleText = doc.createElement("span");
  titleText.className = "github-pull-wide-title-text";
  tipWhenCut(titleText, listening.signal);
  const labelsEl = doc.createElement("span");
  labelsEl.className = "github-pull-wide-labels";
  frame.slots.title.replaceChildren(numberEl, titleText, labelsEl);

  const authorHost = doc.createElement("span");
  authorHost.className = "github-pull-wide-author";
  const branchesHost = doc.createElement("span");
  branchesHost.className = "github-pull-wide-branches";
  const milestoneHost = doc.createElement("span");
  milestoneHost.className = "github-milestone-pill";
  milestoneHost.hidden = true;
  const reviewHost = doc.createElement("span");
  reviewHost.className = "github-review-decision-pill";
  reviewHost.hidden = true;
  const ageHost = doc.createElement("span");
  ageHost.className = "github-pull-wide-age";
  frame.slots.meta.replaceChildren(authorHost, branchesHost, milestoneHost, reviewHost, ageHost);

  // Reserved trailing slots: async `changes` and `readiness` facets arrive without layout shift.
  const assigneesHost = doc.createElement("span");
  assigneesHost.className = "github-assignee-stack";
  assigneesHost.hidden = true;
  const commentsHost = doc.createElement("span");
  commentsHost.className = "github-comment-count";
  commentsHost.hidden = true;
  const changesHost = doc.createElement("span");
  changesHost.className = "github-pull-wide-changes";
  const readinessHost = doc.createElement("span");
  readinessHost.className = "github-pull-wide-readiness";
  frame.slots.trail.replaceChildren(assigneesHost, commentsHost, changesHost, readinessHost);

  /** @type {string | null} */
  let lastState = null;
  /** @type {string | null} */
  let lastTitle = null;
  /** @type {string | null} */
  let lastAuthorKey = null;
  /** @type {string | null} */
  let lastBranchesKey = null;
  /** @type {string | null} */
  let lastMilestoneKey = null;
  /** @type {string | null} */
  let lastReviewKey = null;
  /** @type {string | null} */
  let lastLabelsKey = null;
  /** @type {string | null} */
  let lastUpdatedAt = null;
  /** @type {string | null} */
  let lastAssigneesKey = null;
  /** @type {number | null} */
  let lastComments = null;
  /** @type {string | null} */
  let lastChangesKey = null;
  /** @type {string | null} */
  let lastReadinessKey = null;

  /** @param {PullWideRowDescription} desc */
  function update(desc) {
    if (desc.state !== lastState) {
      lastState = desc.state;
      leadWrap.replaceChildren(pullStateIcon(desc.state, { named: true }));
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

    const labelsKey = desc.labels
      .map((l) => `${l.name}\x1f${l.color ?? ""}\x1f${l.tip ?? ""}`)
      .join("\0");
    if (labelsKey !== lastLabelsKey) {
      lastLabelsKey = labelsKey;
      labelsEl.hidden = desc.labels.length === 0;
      if (desc.labels.length === 0) {
        labelsEl.replaceChildren();
      } else {
        const { visible, overflowCount, overflowTip } = partitionRowLabels(desc.labels);
        const chips = visible.map((label) => labelChip(label));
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

    // Preserve the actor node and its avatar `<img>` element across live updates whenever the
    // author identity and avatar URL did not change.
    const authorKey = `${desc.author.name}\0${desc.author.avatarUrl ?? ""}\0${desc.author.isBot}`;
    if (authorKey !== lastAuthorKey) {
      lastAuthorKey = authorKey;
      /** @type {Node[]} */
      const parts = [];
      if (mb && typeof mb.actorIdentity === "function") {
        parts.push(
          mb.actorIdentity(desc.author.name, {
            avatar: desc.author.avatarUrl,
          }),
        );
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

    const branchesKey = `${desc.headLabel ?? ""}\0${desc.baseLabel ?? ""}\0${desc.density}`;
    if (branchesKey !== lastBranchesKey) {
      lastBranchesKey = branchesKey;
      if (
        desc.headLabel &&
        desc.baseLabel &&
        desc.density !== "compact" &&
        mb &&
        typeof mb.mergeRefs === "function"
      ) {
        branchesHost.hidden = false;
        branchesHost.replaceChildren(
          mb.mergeRefs(
            { name: desc.headLabel, kind: "remote", menu: false, copy: false },
            { name: desc.baseLabel, kind: "remote", menu: false, copy: false },
            { size: "standard" },
          ),
        );
      } else {
        branchesHost.hidden = true;
        branchesHost.replaceChildren();
      }
    }

    const milestoneVal = desc.density === "compact" ? null : desc.milestone;
    if (milestoneVal !== lastMilestoneKey) {
      lastMilestoneKey = milestoneVal;
      renderMilestonePill(milestoneHost, milestoneVal, doc);
    }

    const reviewVal =
      desc.density === "compact" || desc.state === "merged" || desc.state === "closed"
        ? null
        : desc.reviewDecision;
    if (reviewVal !== lastReviewKey) {
      lastReviewKey = reviewVal;
      const info = reviewVal ? REVIEW_DECISION_LABELS[reviewVal] : null;
      if (info) {
        reviewHost.hidden = false;
        reviewHost.dataset.reviewTone = info.tone;
        reviewHost.textContent = info.label;
      } else {
        reviewHost.hidden = true;
        delete reviewHost.dataset.reviewTone;
        reviewHost.textContent = "";
      }
    }

    if (desc.updatedAt !== lastUpdatedAt) {
      lastUpdatedAt = desc.updatedAt;
      const epoch = desc.updatedAt ? Date.parse(desc.updatedAt) / 1000 : Number.NaN;
      if (Number.isFinite(epoch) && mb && typeof mb.ageLabel === "function") {
        const ageEl = mb.ageLabel(epoch);
        ageEl.setAttribute("data-age-at", String(epoch));
        ageHost.replaceChildren(ageEl);
      } else {
        ageHost.textContent = desc.updatedAt ?? "";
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
      renderCommentCount(commentsHost, desc.commentsCount, doc, mb);
    }

    const changesKey = desc.changes
      ? `${desc.changes.files ?? ""}:${desc.changes.additions ?? ""}:${desc.changes.deletions ?? ""}:${desc.changes.exact}`
      : "";
    if (changesKey !== lastChangesKey) {
      lastChangesKey = changesKey;
      if (
        desc.changes &&
        mb &&
        typeof mb.changeLine === "function" &&
        typeof mb.changeLineNodes === "function"
      ) {
        const line = mb.changeLine({
          statuses: [],
          additions: desc.changes.additions,
          deletions: desc.changes.deletions,
        });
        changesHost.replaceChildren(...mb.changeLineNodes(line));
      } else if (desc.changes) {
        const parts = [];
        if (typeof desc.changes.additions === "number") {
          parts.push(`+${desc.changes.additions}`);
        }
        if (typeof desc.changes.deletions === "number") {
          parts.push(`−${desc.changes.deletions}`);
        }
        changesHost.textContent = parts.join(" ");
      } else {
        changesHost.replaceChildren();
      }
    }

    const readinessKey = desc.readiness
      ? `${desc.readiness.verdict}:${desc.readiness.tone}:${desc.readiness.label}`
      : "";
    if (readinessKey !== lastReadinessKey) {
      lastReadinessKey = readinessKey;
      const icon = readinessIcon(desc.readiness);
      if (icon !== null) {
        readinessHost.replaceChildren(icon);
      } else {
        readinessHost.replaceChildren();
      }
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
 * Wire a refresh tooltip provider onto `MetabrowserRefreshPlan`, queuing it on the global
 * pre-mount queue when `shell-tools` has not yet mounted the plan (`R33`).
 *
 * @param {string} tab
 * @param {() => string | MetabrowserRefreshTooltipTiming | null} detail
 * @returns {() => void}
 */
function registerRefreshTooltip(tab, detail) {
  const plan =
    typeof window !== "undefined" ? (window.MetabrowserRefreshPlan?.plan?.() ?? null) : null;
  if (plan && typeof plan.provideTooltip === "function") {
    return plan.provideTooltip(tab, detail);
  }
  if (typeof window === "undefined") {
    return () => {};
  }
  const queueKey = Symbol.for("metabrowser.pendingRefreshParts");
  const bag = /** @type {Record<symbol, Set<any> | undefined>} */ (/** @type {unknown} */ (window));
  let queue = bag[queueKey];
  if (!queue) {
    queue = new Set();
    bag[queueKey] = queue;
  }
  const entry = {
    kind: "tooltip",
    tab,
    detail,
    release: /** @type {(() => void) | null} */ (null),
    cancelled: false,
  };
  queue.add(entry);
  return () => {
    entry.cancelled = true;
    queue.delete(entry);
    entry.release?.();
    entry.release = null;
  };
}

/**
 * Create a standalone pulls session when `/pulls` is opened before the Pulls sidebar tab
 * has mounted (for example on a direct cold load of `/pulls`).
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} [initialFilter]
 * @param {{statusScan?: (scan: unknown, endedAt: unknown) => void, retellAges?: () => void}} [hooks]
 */
function createStandalonePullsSession(mb, initialFilter = filterFromLocation(), hooks = {}) {
  const requests = browserRequests;
  const listening = new AbortController();
  const { signal } = listening;
  const objects = mb.objects ?? null;
  let disposed = false;

  const controller = createPullsController(
    {
      objects,
      savedData: mb.savedGitHubData,
      requests,
      request: (method, route, options) =>
        pullsRequest(mb.perf, method, route, {
          ...options,
          signal: options.signal ?? signal,
          reportFailure: mb.eventReports?.failure,
        }),
      schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => document.visibilityState === "visible",
      isOnline: () => window.navigator?.onLine !== false,
      formatCount: (count) => mb.formatInteger(count),
      render() {},
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged(state) {
        syncLocationFilter(state);
      },
      retellAges: () => hooks.retellAges?.(),
      statusScan: (scan, endedAt) => hooks.statusScan?.(scan, endedAt),
    },
    { filter: VALID_FILTERS.has(initialFilter) ? initialFilter : "open" },
  );

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("visibilitychange", controller.onVisibilityChange, { signal });
  }
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("focus", controller.onFocus, { signal });
    window.addEventListener("online", controller.onOnline, { signal });
    window.addEventListener("offline", controller.onOffline, { signal });
    window.addEventListener("pagehide", controller.pause, { signal });
    window.addEventListener("pageshow", controller.resume, { signal });
  }

  const releaseRefresh = objects
    ? objects.registerRefreshPart("page", () => controller.refresh())
    : () => {};
  const releaseTooltip = registerRefreshTooltip("page", () => controller.refreshDetail());
  const releaseHealth =
    objects?.registerHealthProvider?.("github-pulls", () => controller.health()) ?? (() => {});

  void controller.start({ shown: true });

  return {
    controller,
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      releaseHealth();
      releaseTooltip();
      releaseRefresh();
      listening.abort();
      controller.dispose();
    },
  };
}

/**
 * Wrap a pulls controller as a `MetabrowserCollectionSource` for `mb.objects`.
 *
 * @param {() => ReturnType<typeof createPullsController> | null} getController
 * @param {string | null} [fixedFilter]
 * @param {{subscribeController?: (onChange: () => void) => () => void}} [options]
 * @returns {MetabrowserCollectionSource}
 */
export function createPullsCollectionSource(getController, fixedFilter = null, options = {}) {
  if (fixedFilter !== null && !VALID_FILTERS.has(fixedFilter)) {
    throw new TypeError(`pulls collection: invalid state ${String(fixedFilter)}`);
  }
  /** @type {Set<() => void>} */
  const listeners = new Set();
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {ReturnType<typeof createPullsController> | null} */
  let attached = null;
  let released = false;

  const emit = () => {
    for (const listener of [...listeners]) {
      try {
        listener();
      } catch (error) {
        console.error("pulls collection subscriber error", error);
      }
    }
  };

  /** @param {boolean} [notifyOnChange] */
  function bind(notifyOnChange = false) {
    if (released) {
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
      ? options.subscribeController(() => {
          bind(true);
        })
      : null;

  bind();

  return {
    scope: "repository",
    rows() {
      const ctrl = bind();
      if (!ctrl) {
        return [];
      }
      return /** @type {MetabrowserObjectRecord[]} */ (ctrl.objects(fixedFilter ?? undefined));
    },
    freshness() {
      const ctrl = bind();
      if (!ctrl) {
        return "pending";
      }
      const info = ctrl.listStatus(fixedFilter ?? undefined);
      if (
        info.rowsCount === 0 &&
        (info.status === "loading" || info.status === "pending" || info.refreshing)
      ) {
        return "pending";
      }
      if (info.status === "unavailable" || info.status === "stale") {
        return "stale";
      }
      if (info.status === "absent") {
        return "absent";
      }
      return info.refreshing ? "stale" : "current";
    },
    more() {
      const ctrl = bind();
      if (ctrl && (fixedFilter === null || ctrl.listStatus(fixedFilter).active)) {
        return ctrl.reachedEnd();
      }
      return Promise.resolve();
    },
    refresh() {
      const ctrl = bind();
      if (ctrl && (fixedFilter === null || ctrl.listStatus(fixedFilter).active)) {
        return ctrl.refresh();
      }
      return Promise.resolve();
    },
    subscribe(listener) {
      bind();
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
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
const registeredStores = new WeakSet();

/**
 * Register the `pull-request` object type, the `pulls` collection, and the
 * `("pull-request", "wide-row")` view on `mb.objects`. Safe to call multiple times.
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function registerPullRequestObjects(mb) {
  const objects = mb.objects;
  if (!objects || typeof objects.registerType !== "function" || registeredStores.has(objects)) {
    return;
  }
  registeredStores.add(objects);

  objects.registerType("pull-request", {
    scope: "repository",
    normalize: normalizePullRequestObject,
  });

  objects.registerCollection("pulls", (ref) => {
    const rawState = ref.params?.state;
    if (rawState !== undefined && (typeof rawState !== "string" || !VALID_FILTERS.has(rawState))) {
      throw new TypeError(`pulls collection: invalid state ${String(rawState)}`);
    }
    const requestedFilter = typeof rawState === "string" ? rawState : null;
    return createPullsCollectionSource(
      () => getActivePullsPanel()?.controller ?? null,
      requestedFilter,
      {
        subscribeController: (onChange) => subscribeActivePullsPanel(() => onChange()),
      },
    );
  });

  objects.registerView("pull-request", "wide-row", {
    describe: (obj, ctx) =>
      describePullWideRow(obj, {
        density: ctx.density,
        state: /** @type {{repoName?: string | null, labels?: Map<string, LabelMeta>} | null} */ (
          ctx.state ?? null
        ),
      }),
    paint: (frame, initial) =>
      paintPullWideRow(frame, /** @type {PullWideRowDescription} */ (initial), mb),
  });
}

/**
 * Render `model.countSummary` and refreshing indicator into `view-header-line` via the
 * public `mb.countPartsNodes` primitive so numbers stay visible and bold (`.summary-number`)
 * per `docs/design-system.md` ("Count Summaries Bold Their Numbers").
 *
 * @param {HTMLElement} lineSlot
 * @param {ReturnType<ReturnType<typeof createPullsController>["model"]>} model
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 */
function renderHeaderLine(lineSlot, model, mb, doc) {
  /** @type {Node[]} */
  const nodes = [];
  if (model.countSummary) {
    const item = doc.createElement("span");
    item.className = "view-header-item";
    const parts = model.countSummary.scope
      ? [...model.countSummary.total, ...model.countSummary.scope]
      : model.countSummary.total;
    if (typeof mb.countPartsNodes === "function") {
      item.append(...mb.countPartsNodes(parts));
    } else {
      item.textContent = parts
        .map((part) =>
          typeof part === "string"
            ? part
            : "number" in part
              ? part.number
              : "status" in part
                ? `${part.count} ${part.letter}`
                : "separator" in part
                  ? part.separator
                  : part.punctuation,
        )
        .join("");
    }
    if (item.childNodes.length > 0 || (item.textContent ?? "").length > 0) {
      nodes.push(item);
    }
  }
  const refreshing = model.connection?.refreshing === true || model.connection?.state === "working";
  if (refreshing) {
    if (nodes.length > 0) {
      const sep = doc.createElement("span");
      sep.className = "summary-punctuation view-header-sep";
      sep.setAttribute("aria-hidden", "true");
      sep.textContent = "·";
      nodes.push(sep);
    }
    const status = doc.createElement("span");
    status.className = "view-header-item mb-refreshing-text";
    status.textContent = "Refreshing…";
    nodes.push(status);
  }
  lineSlot.replaceChildren(...nodes);
}

/**
 * Sync `/pulls` browser URL when state, filters, sort, or density change on `/pulls`.
 *
 * @param {import("./github-list-chrome.js").ListQueryState} query
 */
function syncPullsLocationQuery(query) {
  try {
    const loc = typeof window !== "undefined" ? window.location : null;
    const hist = typeof window !== "undefined" ? window.history : null;
    if (!loc || !hist || typeof hist.pushState !== "function" || loc.pathname !== "/pulls") {
      return;
    }
    const nextHref = formatListPageHref("pull", query);
    const currentHref = `${loc.pathname}${loc.search ?? ""}`;
    if (currentHref !== nextHref) {
      hist.pushState(null, "", nextHref);
      window.MetabrowserShell?.rememberMainTabAddress?.();
    }
  } catch {
    // Ignore history updates in non-browser harnesses.
  }
}

/**
 * Mount the `/pulls` wide-row page in *container* (replaces the former placeholder landing).
 * Shares the Pulls tab's live controller, filter state, `mb.objects` store, and facet lanes
 * (`row-readiness.js` and `row-lines.js`) in default unfiltered mode, and switches cleanly to
 * filtered SQLite windows (`GET /api/plugin/github/pulls?mode=window&...`) whenever search,
 * facet filters, or custom sort are active.
 *
 * @param {HTMLElement} container
 * @param {Record<string, any>} _ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountPullsPage(container, _ctx, mb) {
  registerPullRequestObjects(mb);

  const doc = container.ownerDocument;
  const root = doc.createElement("div");
  root.className = "github-pulls-page";
  root.tabIndex = -1;
  const headerHost = doc.createElement("div");
  headerHost.className = "github-pulls-page-header";
  const toolbarHost = doc.createElement("div");
  toolbarHost.className = "github-list-toolbar-host";
  const statusHost = doc.createElement("div");
  statusHost.className = "github-pulls-page-status";
  statusHost.hidden = true;
  const advisoryEl = doc.createElement("p");
  advisoryEl.className = "notice github-pulls-advisory";
  advisoryEl.setAttribute("data-severity", "warning");
  advisoryEl.setAttribute("role", "status");
  advisoryEl.hidden = true;
  const bodyHost = doc.createElement("div");
  bodyHost.className = "github-pulls-page-body";
  const listHost = doc.createElement("div");
  listHost.className = "github-pulls-page-list";
  const footHost = doc.createElement("div");
  footHost.className = "github-pulls-page-foot";
  bodyHost.append(listHost, footHost);
  root.append(headerHost, toolbarHost, statusHost, advisoryEl, bodyHost);
  container.removeAttribute("data-preview-empty");
  container.replaceChildren(root);

  const listening = new AbortController();
  const { signal } = listening;
  let disposed = false;
  let labelsLoaded = false;
  let labelsInFlight = false;
  let agedIn = Math.floor(Date.now() / AGE_RETELL_MS);
  /** @type {string | null} */
  let lastHeaderLineKey = null;
  /** @type {Map<string, LabelMeta>} */
  const labelMap = new Map();
  /** @type {{repoName: string | null, labels: Map<string, LabelMeta>}} */
  const viewState = { repoName: null, labels: labelMap };

  let pageQuery = parseListQueryFromSearch(
    "pull",
    typeof window !== "undefined" && typeof window.location?.search === "string"
      ? window.location.search
      : "",
  );
  root.dataset.density = pageQuery.density;

  // Filtered-window state used only when `hasCustomServerQuery("pull", pageQuery)` is true.
  /** @type {Record<string, any>[]} */
  let filteredRows = [];
  /** @type {string | null} */
  let filteredNextAfter = null;
  /** @type {import("./github-list-chrome.js").ListFacets | null} */
  let filteredFacets = null;
  /** @type {Record<string, number> | null} */
  let filteredTotals = null;
  let filteredMatched = 0;
  let filteredLoading = false;
  let filteredLoadingMore = false;
  let filteredGeneration = 0;
  /** @type {AbortController | null} */
  let filteredAbort = null;
  /** @type {Set<() => void>} */
  const filteredListeners = new Set();

  function emitFiltered() {
    for (const listener of [...filteredListeners]) {
      try {
        listener();
      } catch (error) {
        console.error("pulls filtered collection subscriber error", error);
      }
    }
  }

  const isFilteredMode = () => hasCustomServerQuery("pull", pageQuery);

  /** @param {{append?: boolean, staleRetried?: boolean}} [opts] */
  async function loadFilteredWindow(opts = {}) {
    if (disposed || !isFilteredMode()) {
      return;
    }
    const append = opts.append === true;
    if (append) {
      if (filteredLoadingMore || filteredNextAfter === null) {
        return;
      }
      filteredLoadingMore = true;
      syncChrome();
    } else {
      filteredGeneration += 1;
      filteredAbort?.abort();
      filteredAbort = new AbortController();
      filteredLoading = true;
      filteredLoadingMore = false;
      filteredNextAfter = null;
      emitFiltered();
      syncChrome();
    }
    const mine = filteredGeneration;
    const reqSignal = filteredAbort?.signal ?? signal;
    const params = formatListQueryParams("pull", pageQuery, {
      limit: FILTERED_WINDOW_ROWS,
      after: append ? filteredNextAfter : null,
    });
    const route = `${PULLS_API_ROUTE}?${params.toString()}`;
    let reloadFresh = false;
    try {
      const answer = await pullsRequest(mb.perf, "GET", route, { signal: reqSignal });
      if (disposed || mine !== filteredGeneration) {
        return;
      }
      if (
        append &&
        answer.status === 409 &&
        answer.body &&
        typeof answer.body === "object" &&
        /** @type {Record<string, any>} */ (answer.body).code === "catalog_stale"
      ) {
        filteredNextAfter = null;
        reloadFresh = opts.staleRetried !== true;
      } else if (answer.status === 200 && answer.body && typeof answer.body === "object") {
        const body = /** @type {Record<string, any>} */ (answer.body);
        const incoming = Array.isArray(body.rows) ? body.rows : [];
        if (append) {
          const seen = new Set(filteredRows.map((r) => r.number));
          for (const row of incoming) {
            if (typeof row?.number === "number" && !seen.has(row.number)) {
              seen.add(row.number);
              filteredRows.push(row);
            }
          }
        } else {
          filteredRows = [...incoming];
        }
        filteredNextAfter =
          typeof body.next_after === "string" || typeof body.next_after === "number"
            ? String(body.next_after)
            : null;
        filteredMatched = typeof body.matched === "number" ? body.matched : filteredRows.length;
        if (body.filter_totals && typeof body.filter_totals === "object") {
          filteredTotals = body.filter_totals;
        }
        if (body.facets && typeof body.facets === "object") {
          filteredFacets = body.facets;
        }
        if (objects && incoming.length > 0) {
          for (const raw of incoming) {
            if (raw && typeof raw === "object" && raw.type === "pull-request") {
              try {
                objects.put(/** @type {MetabrowserObjectRecord} */ (raw), {
                  feed: "pulls:filtered",
                });
              } catch {
                // Skip non-canonical rows.
              }
            }
          }
        }
      }
    } catch {
      // Leave previous state intact on aborted/failed filtered read.
    } finally {
      if (!disposed && mine === filteredGeneration) {
        filteredLoading = false;
        filteredLoadingMore = false;
        emitFiltered();
        syncChrome();
        if (reloadFresh) {
          void loadFilteredWindow({ append: false, staleRetried: true });
        }
      }
    }
  }

  /** Retell relative ages in place across mounted wide rows once per wall-clock minute. */
  function retellAges() {
    if (disposed || typeof mb.retellAge !== "function") {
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

  /**
   * Load cached repository label colors once uncolored labels appear. Aborts cleanly on
   * disposal and retries on subsequent controller updates if a transient error or initial
   * `state: "absent"` occurred.
   */
  function ensureLabelColors() {
    if (labelsLoaded || labelsInFlight || disposed || !mb.objects) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const needsColors = ctrl
      .objects()
      .some(
        (obj) =>
          Array.isArray(obj.labels) &&
          obj.labels.some(
            (entry) =>
              entry && typeof entry === "object" && typeof entry.name === "string" && !entry.color,
          ),
      );
    if (!needsColors) {
      return;
    }
    labelsInFlight = true;
    void pullsRequest(mb.perf, "GET", LABELS_ROUTE, { signal })
      .then((answer) => {
        labelsInFlight = false;
        if (disposed || answer.status !== 200 || !answer.body || typeof answer.body !== "object") {
          return;
        }
        const body = /** @type {{state?: unknown, labels?: unknown[]}} */ (answer.body);
        if (body.state === "absent" || !Array.isArray(body.labels)) {
          return;
        }
        labelsLoaded = true;
        let added = false;
        for (const item of body.labels) {
          if (item && typeof item === "object") {
            const entry = /** @type {Record<string, unknown>} */ (item);
            if (typeof entry.name === "string") {
              labelMap.set(entry.name, {
                name: entry.name,
                color: typeof entry.color === "string" ? entry.color : null,
                description: typeof entry.description === "string" ? entry.description : null,
              });
              added = true;
            }
          }
        }
        if (added) {
          listHandle?.sync();
        }
      })
      .catch(() => {
        labelsInFlight = false;
      });
  }

  // Page-owned facet lanes share `documentRowLines` and `documentReadiness` across surfaces
  // while keeping `/pulls`'s viewport `want()` window independent of the Pulls sidebar tab (A10).
  const objects = mb.objects ?? null;
  const pageRowLines =
    typeof mb.whenIdle !== "function"
      ? null
      : createRowLines({
          read: (numbers, readSignal) =>
            browserRequests.readMetadata(
              (s) =>
                pullsRequest(
                  mb.perf,
                  "GET",
                  `${PULL_FILES_SUMMARY_ROUTE}?numbers=${numbers.join(",")}`,
                  {
                    signal: s,
                  },
                ),
              readSignal,
            ),
          schedule: (callback) => mb.whenIdle(callback, { timeout: 250 }),
          cancel: (cancel) => /** @type {() => void} */ (cancel)(),
          settle() {},
          isVisible: () => document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            const ctrl = currentController();
            if (objects && ctrl) {
              const source = ctrl.source();
              const targets = numbers ?? mountedRowNumbers();
              publishPullFacets(objects, source, targets, (n) => ctrl.object(n));
            }
          },
        });

  const pageRowReadiness =
    typeof mb.whenIdle !== "function"
      ? null
      : createRowReadiness({
          requests: browserRequests,
          read: (numbers, readSignal) =>
            pullsRequest(mb.perf, "GET", `${PULL_STATUSES_ROUTE}?numbers=${numbers.join(",")}`, {
              signal: readSignal,
            }),
          schedule: (callback) => mb.whenIdle(callback, { timeout: 400 }),
          cancel: (cancel) => /** @type {() => void} */ (cancel)(),
          settle() {},
          isVisible: () => document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            const ctrl = currentController();
            if (objects && ctrl) {
              const source = ctrl.source();
              const targets = numbers ?? mountedRowNumbers();
              publishPullFacets(objects, source, targets, (n) => ctrl.object(n));
            }
          },
        });

  const initialUrlFilter = filterFromLocation();
  let userChangedFilterInStandalone = false;
  let standalone = /** @type {ReturnType<typeof createStandalonePullsSession> | null} */ (null);
  let activeSession = getActivePullsPanel();
  if (activeSession === null) {
    standalone = createStandalonePullsSession(mb, initialUrlFilter, {
      retellAges,
      statusScan: (scan, endedAt) => pageRowReadiness?.scanned(scan, endedAt),
    });
  } else {
    activeSession.ensureStarted?.();
    if (
      typeof window !== "undefined" &&
      window.location?.pathname === "/pulls" &&
      activeSession.controller.model().filter !== initialUrlFilter
    ) {
      activeSession.controller.setFilter(initialUrlFilter, { fromAddress: true });
    }
  }
  const currentSession = () => activeSession ?? standalone;
  const currentController = () => currentSession()?.controller ?? null;

  /** @type {Set<() => void>} */
  const controllerChangeListeners = new Set();
  const notifyControllerChanged = () => {
    for (const listener of [...controllerChangeListeners]) {
      listener();
    }
  };

  /** @type {MetabrowserViewHeaderFrameHandle | null} */
  let headerFrame = null;
  /** @type {ReturnType<typeof createListStateTabs> | null} */
  let filterTabs = null;
  /** @type {MetabrowserObjectListHandle | null} */
  let listHandle = null;
  /** @type {ReturnType<typeof mountListToolbar> | null} */
  let toolbar = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let unsubListFacets = null;
  /** @type {MetabrowserCollectionSource | null} */
  let collectionSource = null;
  const operationalStatus =
    typeof mb.mountOperationalStatus === "function"
      ? mb.mountOperationalStatus(statusHost, {
          scope: "pulls.page",
          activate: () => {
            const ctrl = currentController();
            if (!ctrl) {
              return;
            }
            if (ctrl.model().connection?.action === "reset_data") {
              void ctrl.resetSavedData();
            } else {
              void ctrl.refresh();
            }
          },
          restoreFocus() {
            root.focus?.({ preventScroll: true });
          },
        })
      : null;

  // One persistent Load More button node so live `syncChrome()` updates never drop focus (A5).
  const loadMoreBtn = doc.createElement("button");
  loadMoreBtn.type = "button";
  loadMoreBtn.className = "btn github-pulls-load-more";
  loadMoreBtn.textContent = "Load more pull requests";
  loadMoreBtn.hidden = true;
  loadMoreBtn.addEventListener("click", () => {
    if (isFilteredMode()) {
      void loadFilteredWindow({ append: true });
    } else {
      void currentController()?.reachedEnd();
    }
  });
  const loadMoreProgress =
    typeof mb.createLoadingProgress === "function"
      ? mb.createLoadingProgress("updating", "Loading more pull requests", doc)
      : null;
  if (loadMoreProgress) {
    loadMoreProgress.hidden = true;
  }
  footHost.hidden = true;
  footHost.replaceChildren(...(loadMoreProgress ? [loadMoreBtn, loadMoreProgress] : [loadMoreBtn]));

  const repoCtx = window.METABROWSER_REPOSITORY_CONTEXT;
  if (repoCtx && typeof repoCtx.owner === "string" && typeof repoCtx.name === "string") {
    viewState.repoName = `${repoCtx.owner}/${repoCtx.name}`;
  }

  /** Read the PR numbers currently mounted in `object-list.js`'s viewport window. */
  function mountedRowNumbers() {
    if (!listHandle) {
      return [];
    }
    /** @type {number[]} */
    const out = [];
    for (const child of listHandle.element.childNodes ?? []) {
      const el = /** @type {HTMLElement} */ (child);
      if (el?.classList?.contains("mb-object-item") && typeof el.dataset?.objectId === "string") {
        const num = Number(el.dataset.objectId);
        if (Number.isInteger(num) && num > 0) {
          out.push(num);
        }
      }
    }
    return out;
  }

  /** Ask page-owned `rowLines` and `rowReadiness` for the mounted rows so facets flow into `mb.objects`. */
  function requestVisibleFacets() {
    if (disposed || (!pageRowLines && !pageRowReadiness)) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const source = ctrl.source();
    const mounted = mountedRowNumbers();
    if (mounted.length === 0) {
      return;
    }
    /** @type {{number: number, head: string | null}[]} */
    const lineRows = [];
    /** @type {{number: number, head: string | null, state: import("./pull-state.js").PullState | null}[]} */
    const readyRows = [];
    for (const number of mounted) {
      const obj = ctrl.object(number);
      const head =
        obj && typeof obj.head === "object" && obj.head !== null && typeof obj.head.sha === "string"
          ? obj.head.sha
          : null;
      const state =
        obj && typeof obj.state === "string" && VALID_STATES.has(obj.state)
          ? /** @type {import("./pull-state.js").PullState} */ (obj.state)
          : null;
      lineRows.push({ number, head });
      readyRows.push({ number, head, state });
    }
    pageRowLines?.want(lineRows, source);
    pageRowReadiness?.want(readyRows, source);
  }

  /** Sync header counts, filter tabs, toolbar facets, and footer Load more button. */
  function syncChrome() {
    if (disposed) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const model = ctrl.model();
    const filtered = isFilteredMode();
    if (!filtered && pageQuery.state !== model.filter && VALID_FILTERS.has(model.filter)) {
      pageQuery = {
        ...pageQuery,
        state: /** @type {import("./github-list-chrome.js").ListStateFilter} */ (model.filter),
      };
    }
    const activeFacets = (filtered ? filteredFacets : null) ?? ctrl.facets?.() ?? {};
    toolbar?.sync(pageQuery, activeFacets);
    root.dataset.density = pageQuery.density;

    operationalStatus?.update(model.operation);
    advisoryEl.textContent = model.advisory ?? "";
    advisoryEl.hidden = model.advisory === null;
    const repo = repositoryName(ctrl.source() ?? model.github);
    if (repo !== null) {
      viewState.repoName = repo;
    }
    if (headerFrame !== null) {
      const eyebrowHtml = viewState.repoName
        ? `<span class="file-header-path">${mb.escapeHtml(viewState.repoName)}</span>`
        : "";
      headerFrame.update({ eyebrowHtml });
      const refreshing =
        model.connection?.refreshing === true || model.connection?.state === "working";
      if (filtered) {
        const lineKey = JSON.stringify(["filtered", filteredMatched, filteredLoading, refreshing]);
        if (lineKey !== lastHeaderLineKey) {
          lastHeaderLineKey = lineKey;
          const item = doc.createElement("span");
          item.className = "view-header-item";
          const label =
            filteredMatched === 1 ? " matching pull request" : " matching pull requests";
          if (typeof mb.countPartsNodes === "function") {
            item.append(
              ...mb.countPartsNodes([{ number: mb.formatInteger(filteredMatched) }, label]),
            );
          } else {
            item.textContent = `${filteredMatched}${label}`;
          }
          headerFrame.slots.line.replaceChildren(item);
        }
      } else {
        const lineKey = JSON.stringify([model.countSummary, refreshing]);
        if (lineKey !== lastHeaderLineKey) {
          lastHeaderLineKey = lineKey;
          renderHeaderLine(headerFrame.slots.line, model, mb, doc);
        }
      }
      filterTabs?.sync(
        filtered ? pageQuery.state : model.filter,
        (filtered ? filteredTotals : null) ?? model.filterTotals,
      );
    }
    const canLoadMore = filtered
      ? filteredNextAfter !== null && !filteredLoadingMore
      : model.canLoadMore;
    const loadingMore = filtered ? filteredLoadingMore : model.loadingMore;
    if (canLoadMore) {
      footHost.hidden = false;
      loadMoreBtn.hidden = false;
      loadMoreBtn.disabled = false;
      loadMoreBtn.removeAttribute("aria-busy");
      if (loadMoreProgress) {
        loadMoreProgress.hidden = true;
      }
    } else if (loadingMore) {
      footHost.hidden = false;
      loadMoreBtn.hidden = false;
      loadMoreBtn.disabled = true;
      loadMoreBtn.setAttribute("aria-busy", "true");
      if (loadMoreProgress) {
        loadMoreProgress.hidden = false;
      }
    } else {
      footHost.hidden = true;
      loadMoreBtn.hidden = true;
      loadMoreBtn.disabled = false;
      loadMoreBtn.removeAttribute("aria-busy");
      if (loadMoreProgress) {
        loadMoreProgress.hidden = true;
      }
    }
    retellAges();
    requestVisibleFacets();
    ensureLabelColors();
  }

  function bindController() {
    unsubController?.();
    detachSurface?.();
    unsubController = null;
    detachSurface = null;
    const ctrl = currentController();
    if (ctrl !== null) {
      detachSurface = ctrl.attachSurface();
      unsubController = ctrl.subscribe(() => {
        syncChrome();
      });
    }
    syncChrome();
  }

  function exitFilteredMode() {
    filteredGeneration += 1;
    filteredAbort?.abort();
    filteredAbort = null;
    filteredLoading = false;
    filteredLoadingMore = false;
    filteredRows = [];
    filteredNextAfter = null;
    emitFiltered();
  }

  /** @param {import("./github-list-chrome.js").ListQueryState} nextQuery @param {{fromAddress?: boolean}} [opts] */
  function applyPullsQuery(nextQuery, opts = {}) {
    const prevQuery = pageQuery;
    const wasFiltered = isFilteredMode();
    pageQuery = { ...nextQuery, labels: [...nextQuery.labels] };
    root.dataset.density = pageQuery.density;
    listHandle?.setDensity?.(pageQuery.density === "compact" ? "compact" : "default");
    if (!opts.fromAddress) {
      syncPullsLocationQuery(pageQuery);
    }
    const serverQueryChanged =
      formatListQueryParams("pull", prevQuery, { limit: 100 }).toString() !==
      formatListQueryParams("pull", pageQuery, { limit: 100 }).toString();
    if (isFilteredMode()) {
      if (serverQueryChanged || !wasFiltered) {
        void loadFilteredWindow({ append: false });
      } else {
        syncChrome();
        listHandle?.sync();
      }
    } else {
      if (wasFiltered) {
        exitFilteredMode();
      }
      if (currentController()?.model().filter !== pageQuery.state) {
        if (standalone !== null) {
          userChangedFilterInStandalone = true;
        }
        currentController()?.setFilter(pageQuery.state, { fromAddress: true });
      }
      syncChrome();
      listHandle?.sync();
    }
  }

  const unsubActivePanel = subscribeActivePullsPanel((next) => {
    if (disposed) {
      return;
    }
    if (next !== null && standalone !== null) {
      const chosenFilter = userChangedFilterInStandalone
        ? standalone.controller.model().filter
        : null;
      standalone.dispose();
      standalone = null;
      userChangedFilterInStandalone = false;
      activeSession = next;
      if (chosenFilter !== null && next.controller.model().filter !== chosenFilter) {
        const locationMatches =
          typeof window !== "undefined" &&
          window.location?.pathname === "/pulls" &&
          filterFromLocation() === chosenFilter;
        next.controller.setFilter(
          chosenFilter,
          locationMatches ? { fromAddress: true } : undefined,
        );
      }
      bindController();
      if (isFilteredMode()) {
        void loadFilteredWindow({ append: false });
      }
      notifyControllerChanged();
      listHandle?.sync();
    } else if (next !== null && next !== activeSession) {
      activeSession = next;
      bindController();
      if (isFilteredMode()) {
        void loadFilteredWindow({ append: false });
      }
      notifyControllerChanged();
      listHandle?.sync();
    } else if (next === null && activeSession !== null) {
      const preservedFilter = activeSession.controller.model().filter;
      activeSession = null;
      standalone = createStandalonePullsSession(mb, preservedFilter, {
        retellAges,
        statusScan: (scan, endedAt) => pageRowReadiness?.scanned(scan, endedAt),
      });
      bindController();
      if (isFilteredMode()) {
        void loadFilteredWindow({ append: false });
      }
      notifyControllerChanged();
      listHandle?.sync();
    }
  });

  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener(
      "popstate",
      () => {
        if (disposed || window.location.pathname !== "/pulls") {
          return;
        }
        const nextQuery = parseListQueryFromSearch("pull", window.location.search);
        applyPullsQuery(nextQuery, { fromAddress: true });
      },
      { signal },
    );
  }

  const ageTimer =
    typeof window !== "undefined" && typeof window.setInterval === "function"
      ? window.setInterval(retellAges, AGE_RETELL_MS)
      : null;

  toolbar = mountListToolbar(toolbarHost, {
    entity: "pull",
    query: pageQuery,
    facets: currentController()?.facets?.() ?? {},
    mb,
    onChange(nextQuery) {
      applyPullsQuery(nextQuery);
    },
  });

  bindController();
  if (isFilteredMode()) {
    void loadFilteredWindow({ append: false });
  }

  // Mount SDK view-header frame and shared object list asynchronously.
  const iconEl = pullStateIcon("open", { named: false });
  const iconHtml = iconEl.outerHTML ?? "";

  const headerReady =
    typeof mb.mountViewHeaderFrame === "function"
      ? mb
          .mountViewHeaderFrame(headerHost, {
            eyebrowHtml: viewState.repoName
              ? `<span class="file-header-path">${mb.escapeHtml(viewState.repoName)}</span>`
              : "",
            iconHtml,
            title: "Pull Requests",
            lineHtml: "",
            tabsHtml: " ",
            counterpart: true,
          })
          .then((frame) => {
            if (disposed) {
              frame.dispose();
              return;
            }
            headerFrame = frame;
            lastHeaderLineKey = null;
            if (frame.slots.tabs !== null) {
              filterTabs = createListStateTabs(
                doc,
                (nextFilter) => {
                  applyPullsQuery({
                    ...pageQuery,
                    state: nextFilter,
                    substate: nextFilter !== pageQuery.state ? null : pageQuery.substate,
                  });
                },
                mb,
                "data-pulls-filter",
              );
              frame.slots.tabs.replaceChildren(...filterTabs.nodes);
            }
            if (typeof mb.mountCounterpart === "function") {
              void mb.mountCounterpart(frame.slots.end, "/pulls");
            }
            syncChrome();
          })
          .catch((error) => {
            console.error("Failed to mount /pulls header frame", error);
          })
      : Promise.resolve();

  collectionSource = createPullsCollectionSource(currentController, null, {
    subscribeController: (onChange) => {
      controllerChangeListeners.add(onChange);
      return () => {
        controllerChangeListeners.delete(onChange);
      };
    },
  });
  const collectionHandle = /** @type {MetabrowserCollectionHandle} */ (
    Object.freeze({
      ref: { name: "pulls" },
      rows: () =>
        isFilteredMode()
          ? /** @type {MetabrowserObjectRecord[]} */ (filteredRows)
          : (collectionSource?.rows() ?? []),
      freshness: () =>
        isFilteredMode()
          ? filteredLoading && filteredRows.length === 0
            ? "pending"
            : "current"
          : (collectionSource?.freshness() ?? "pending"),
      more: () =>
        isFilteredMode()
          ? loadFilteredWindow({ append: true })
          : (collectionSource?.more?.() ?? Promise.resolve()),
      refresh: () =>
        isFilteredMode()
          ? loadFilteredWindow({ append: false })
          : (collectionSource?.refresh?.() ?? Promise.resolve()),
      subscribe: (/** @type {() => void} */ listener) => {
        const unsubBase = collectionSource?.subscribe(listener) ?? (() => {});
        filteredListeners.add(listener);
        return () => {
          unsubBase();
          filteredListeners.delete(listener);
        };
      },
      release: () => {
        filteredListeners.clear();
        collectionSource?.release?.();
      },
    })
  );

  const scrollRoot =
    /** @type {HTMLElement | null} */ (container.closest?.("#preview-pane")) ?? container;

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
            ariaLabel: "Pull requests",
            // The list's own sentence for an empty list, the one the Pulls tab says
            // (`describePulls`), or a filtered empty state with a Clear filters action, and
            // nothing while loading or when operational status explains a failure.
            renderEmpty(emptyContainer) {
              const model = currentController()?.model() ?? null;
              const filtered = hasActiveListFilters("pull", pageQuery);
              if (filtered) {
                if (isFilteredMode() && filteredLoading) {
                  emptyContainer.replaceChildren();
                  return;
                }
                const info = describeListEmptyState("pull", {
                  state: pageQuery.state,
                  hasFilters: true,
                  reason: null,
                });
                const wrap = doc.createElement("div");
                wrap.className = "mb-object-empty";
                const msg = doc.createElement("p");
                msg.textContent = info.text;
                wrap.append(msg);
                if (info.canClearFilters) {
                  const btn = doc.createElement("button");
                  btn.type = "button";
                  btn.className = "btn";
                  btn.textContent = "Clear filters";
                  btn.addEventListener("click", () => {
                    const defaults = defaultListQuery("pull");
                    applyPullsQuery({
                      ...defaults,
                      state: pageQuery.state,
                      density: pageQuery.density,
                    });
                  });
                  wrap.append(btn);
                }
                emptyContainer.replaceChildren(wrap);
                return;
              }
              const empty = model?.empty ?? null;
              if (empty === null) {
                emptyContainer.replaceChildren();
                return;
              }
              const emptyEl = doc.createElement("div");
              emptyEl.className = "mb-object-empty";
              emptyEl.textContent = empty;
              emptyContainer.replaceChildren(emptyEl);
            },
            state: viewState,
            onActivate(object) {
              if (activeSession?.controller.snapshot().shown && typeof object.number === "number") {
                activeSession.controller.activate(object.number);
                return;
              }
              const number =
                typeof object.number === "number" &&
                Number.isInteger(object.number) &&
                object.number > 0
                  ? object.number
                  : null;
              const rawHref = typeof object.href === "string" ? object.href : null;
              const safeHref =
                rawHref !== null && /^\/pull\/[1-9][0-9]{0,9}(?:$|\/|[?#])/.test(rawHref)
                  ? rawHref
                  : number !== null
                    ? `/pull/${number}`
                    : null;
              if (safeHref !== null) {
                if (mb.navigation?.openRoute?.(safeHref) === true) {
                  return;
                }
                window.location.assign(safeHref);
              }
            },
          })
          .then((handle) => {
            if (disposed) {
              handle.dispose();
              return;
            }
            listHandle = handle;
            handle.setDensity?.(pageQuery.density === "compact" ? "compact" : "default");
            // Register after `mountList`'s own listeners so mounted `.mb-object-item` nodes
            // reflect the latest collection snapshot and scroll window before requesting facets.
            unsubListFacets = collectionHandle.subscribe(() => {
              requestVisibleFacets();
            });
            scrollRoot?.addEventListener(
              "scroll",
              () => {
                requestVisibleFacets();
              },
              { passive: true, signal },
            );
            requestVisibleFacets();
          })
          .catch((error) => {
            console.error("Failed to mount /pulls object list", error);
          })
      : Promise.resolve();

  void Promise.all([headerReady, listReady]);

  return Object.freeze({
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      listening.abort();
      if (ageTimer !== null && typeof window !== "undefined") {
        window.clearInterval(ageTimer);
      }
      unsubActivePanel();
      unsubListFacets?.();
      unsubController?.();
      detachSurface?.();
      pageRowLines?.dispose();
      pageRowReadiness?.dispose();
      filteredAbort?.abort();
      filteredListeners.clear();
      toolbar?.dispose();
      operationalStatus?.dispose();
      listHandle?.dispose();
      collectionSource?.release?.();
      headerFrame?.dispose();
      standalone?.dispose();
      controllerChangeListeners.clear();
      root.remove();
    },
  });
}
