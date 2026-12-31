// The `/pulls` wide-row page and `mb.objects` pull-request bindings (mb-tbuc).
//
// Registers the `pull-request` object type, the shared `pulls` collection, and the
// `("pull-request", "wide-row")` view (`describePullWideRow` + `paintPullWideRow`) on
// `mb.objects`. Mounted at `/pulls` inside the SDK view-header frame (`mb.mountViewHeaderFrame`)
// on `mb.objects.mountList`, sharing the Pulls tab's live controller, filter state, and
// atomic `readiness` and `changes` facet lanes so navigating between the Pulls tab and `/pulls`
// paints immediately from memory with zero duplicate polling.

import { describeGitHubEntity, renderCommentTally } from "./entity-presentation.js";
import { createFilteredPulls, describeFilteredPulls } from "./filtered-pulls.js";
import {
  createListPageShell,
  createListStateTabs,
  defaultListQuery,
  formatListPageHref,
  hasActiveListFilters,
  hasCustomServerQuery,
  mountListToolbar,
  parseListQueryFromSearch,
  partitionRowLabels,
  renderAssigneeStack,
  renderListHeaderLine,
  renderListPageEmpty,
  renderMilestonePill,
} from "./github-list-chrome.js";
import { browserRequests } from "./operational-requests.js";
import { isPlainClick, labelChip, tipWhenCut } from "./pull-page.js";
import { readinessForState, readinessIcon } from "./pull-readiness.js";
import { displayState, pullStateIcon } from "./pull-state.js";
import {
  createPullsController,
  getActivePullsPanel,
  isEnvelope,
  isFailing,
  publishPullFacets,
  pullsRequest,
  repositoryName,
  subscribeActivePullsPanel,
} from "./pulls-panel.js";
import { createRowLines, PULL_FILES_SUMMARY_ROUTE } from "./row-lines.js";
import { createRowReadiness, PULL_STATUSES_ROUTE } from "./row-readiness.js";

const LABELS_ROUTE = "/api/plugin/github/labels";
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
  const entity = describeGitHubEntity("pull", object, {
    repoName: ctx.state?.repoName ?? null,
    knownLabels: ctx.state?.labels ?? null,
  });
  const state = /** @type {import("./pull-state.js").PullState} */ (entity.displayState);
  const headSha = entity.headSha;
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

  return {
    number: entity.number,
    href: entity.href,
    state,
    stateLabel: entity.stateLabel,
    title: entity.title,
    author: entity.author,
    headLabel: entity.headLabel,
    baseLabel: entity.baseLabel,
    labels: entity.labels,
    assignees: entity.assignees,
    milestone: entity.milestone,
    reviewDecision: entity.reviewDecision,
    commentsCount: entity.commentsCount,
    updatedAt: entity.updatedAt,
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

  const titleText = doc.createElement("span");
  titleText.className = "github-pull-wide-title-text";
  tipWhenCut(titleText, listening.signal);
  const labelsEl = doc.createElement("span");
  labelsEl.className = "github-pull-wide-labels";
  frame.slots.title.replaceChildren(titleText, labelsEl);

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
  const commentsHost = doc.createElement("span");
  commentsHost.className = "github-comment-count";
  commentsHost.hidden = true;
  frame.slots.meta.replaceChildren(
    authorHost,
    branchesHost,
    milestoneHost,
    reviewHost,
    ageHost,
    commentsHost,
  );

  // Trailing column (`mb-zm0p`): upper-right `[Assignees] [Readiness] #N` aligned with
  // Title row (mirroring the Pulls nav column), and lower-right `+N −M` directly below `#N`.
  const assigneesHost = doc.createElement("span");
  assigneesHost.className = "github-assignee-stack";
  assigneesHost.hidden = true;
  const readinessHost = doc.createElement("span");
  readinessHost.className = "github-pull-wide-readiness";
  const numberEl = doc.createElement("span");
  numberEl.className = "github-pull-wide-number";
  const trailTop = doc.createElement("span");
  trailTop.className = "github-pull-wide-trail-top";
  trailTop.append(assigneesHost, readinessHost, numberEl);
  const changesHost = doc.createElement("span");
  changesHost.className = "github-pull-wide-changes";
  frame.slots.trail.replaceChildren(trailTop, changesHost);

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
      renderCommentTally(commentsHost, desc.commentsCount, { doc, mb, density: "overview" });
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
  let paused = false;
  let activeAbort = new AbortController();
  let releaseRefresh = () => {};
  let releaseTooltip = () => {};
  let releaseHealth = () => {};

  const isVisible = () => !paused && document.visibilityState === "visible";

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
      isVisible,
      isOnline: () =>
        window.navigator?.onLine !== false &&
        /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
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

  function attachActive() {
    activeAbort.abort();
    activeAbort = new AbortController();
    const activeSignal = activeAbort.signal;
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener(
        "visibilitychange",
        () => {
          if (!paused && !disposed) {
            controller.onVisibilityChange();
          }
        },
        { signal: activeSignal },
      );
    }
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener(
        "focus",
        () => {
          if (!paused && !disposed) {
            controller.onFocus();
          }
        },
        { signal: activeSignal },
      );
      window.addEventListener(
        "online",
        () => {
          if (
            !paused &&
            !disposed &&
            /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true
          ) {
            controller.onOnline();
          }
        },
        { signal: activeSignal },
      );
      window.addEventListener(
        "offline",
        () => {
          if (!paused && !disposed) {
            controller.onOffline();
          }
        },
        { signal: activeSignal },
      );
      window.addEventListener(
        "metabrowser:connectivity",
        () => {
          if (paused || disposed) {
            return;
          }
          const nowOnline =
            window.navigator?.onLine !== false &&
            /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true;
          if (nowOnline) {
            controller.onOnline();
          } else {
            controller.onOffline();
          }
        },
        { signal: activeSignal },
      );
      window.addEventListener(
        "pagehide",
        () => {
          if (!paused && !disposed) {
            controller.pause();
          }
        },
        { signal: activeSignal },
      );
      window.addEventListener(
        "pageshow",
        () => {
          if (!disposed && isVisible()) {
            controller.resume();
          }
        },
        { signal: activeSignal },
      );
    }

    releaseHealth();
    releaseTooltip();
    releaseRefresh();
    releaseRefresh = objects
      ? objects.registerRefreshPart("page", () => controller.refresh())
      : () => {};
    releaseTooltip =
      objects?.registerRefreshTooltip?.("page", () => controller.refreshDetail()) ?? (() => {});
    releaseHealth =
      objects?.registerHealthProvider?.("github-pulls", () => controller.health()) ?? (() => {});
  }

  function detachActive() {
    activeAbort.abort();
    releaseHealth();
    releaseHealth = () => {};
    releaseTooltip();
    releaseTooltip = () => {};
    releaseRefresh();
    releaseRefresh = () => {};
  }

  attachActive();
  void controller.start({ shown: true });

  return {
    controller,
    pause() {
      if (disposed || paused) {
        return;
      }
      paused = true;
      detachActive();
      controller.pause();
    },
    resume() {
      if (disposed || !paused) {
        return;
      }
      paused = false;
      attachActive();
      controller.resume();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      paused = true;
      detachActive();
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
 * @returns {MetabrowserCollectionSource & {pause(): void, resume(): void}}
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
  let paused = false;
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
 * (`row-readiness.js` and `row-lines.js`), and shows a filtered window of the same saved list
 * (filtered-pulls.js) whenever search, facet filters, or custom sort are active.
 *
 * @param {HTMLElement} container
 * @param {Record<string, any>} _ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountPullsPage(container, _ctx, mb) {
  registerPullRequestObjects(mb);

  const doc = container.ownerDocument;
  const listening = new AbortController();
  const { signal } = listening;
  let sessionAbort = new AbortController();
  const PULL_HOVER_PREFETCH_MS = 60;
  const PULLS_PAGE_TOP_ROWS = 5;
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
  function pullNumberFromTarget(target) {
    if (!(target instanceof Element)) {
      return null;
    }
    const item = target.closest(".mb-object-item[data-object-id], [data-number]");
    if (!item) {
      return null;
    }
    const raw = item.getAttribute("data-object-id") ?? item.getAttribute("data-number");
    const num = Number(raw);
    return Number.isSafeInteger(num) && num >= 1 ? num : null;
  }

  /** @param {number} num @param {AbortSignal} [warmSignal] */
  function warmPullIntent(num, warmSignal) {
    if (!Number.isSafeInteger(num) || num <= 0 || suspended || stopped || disposed) {
      return;
    }
    void mb.prefetchCounterpart?.(`/pull/${num}`)?.catch?.(() => {});
    if (activeSession?.peekPull) {
      activeSession.peekPull(num);
      activeSession.warmPulls?.([num]);
      return;
    }
    void pullsRequest(mb.perf, "GET", `/api/plugin/github/pull?number=${num}&warm=1`, {
      signal: warmSignal ?? sessionAbort.signal,
    }).catch(() => {});
  }

  /** @param {number[]} candidates */
  function scheduleTopPullsWarmup(candidates) {
    if (suspended || stopped || disposed) {
      return;
    }
    /** @type {number[]} */
    const topNums = [];
    for (const num of candidates) {
      if (Number.isSafeInteger(num) && num >= 1 && !topNums.includes(num)) {
        topNums.push(num);
        if (topNums.length >= PULLS_PAGE_TOP_ROWS) {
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
      if (suspended || stopped || disposed || warmSignal?.aborted) {
        return;
      }
      if (activeSession?.warmPulls) {
        activeSession.warmPulls(topNums);
        for (const num of topNums) {
          if (suspended || stopped || disposed || warmSignal?.aborted) {
            return;
          }
          await Promise.resolve(mb.prefetchCounterpart?.(`/pull/${num}`)).catch(() => {});
        }
        return;
      }
      for (const num of topNums) {
        if (suspended || stopped || disposed || warmSignal?.aborted) {
          return;
        }
        await Promise.resolve(mb.prefetchCounterpart?.(`/pull/${num}`)).catch(() => {});
        if (suspended || stopped || disposed || warmSignal?.aborted) {
          return;
        }
        await pullsRequest(mb.perf, "GET", `/api/plugin/github/pull?number=${num}&warm=1`, {
          signal: warmSignal ?? sessionAbort.signal,
        }).catch(() => {});
      }
    };

    if (typeof warmup?.registerWarmup === "function") {
      cancelTopWarmup = warmup.registerWarmup(
        "T2",
        "pulls-page:top-rows",
        ({ signal: s }) => run(s),
        { scope: "page:pulls" },
      );
    } else if (typeof mb.whenIdle === "function") {
      const ac = new AbortController();
      const cancelIdle = mb.whenIdle(() => void run(ac.signal), { timeout: 2000 });
      cancelTopWarmup = () => {
        ac.abort();
        cancelIdle();
      };
    }
  }
  const scrollRoot =
    /** @type {HTMLElement | null} */ (container.closest?.("#preview-pane")) ?? container;
  const shell = createListPageShell(container, doc, {
    entity: "pull",
    mb,
    signal,
    scroller: scrollRoot,
    onLoadMore() {
      if (suspended || stopped || disposed) {
        return;
      }
      if (filteredPulls.snapshot() !== null) {
        filteredPulls.more();
      } else {
        void currentController()?.reachedEnd();
      }
    },
    onRetry() {
      if (suspended || stopped || disposed) {
        return;
      }
      if (filteredPulls.snapshot() !== null) {
        filteredPulls.more();
      } else {
        void currentController()?.retryWindow?.();
      }
    },
  });
  const { root, headerHost, toolbarHost, statusHost, advisoryEl, listHost } = shell;

  let suspended = false;
  let stopped = false;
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

  const objects = mb.objects ?? null;
  /** The rows of the filter or order in use; its `snapshot` is null while there is none. */
  const filteredPulls = createFilteredPulls({
    async read(route, readSignal) {
      const response = await browserRequests.readMetadata(
        (s) =>
          pullsRequest(mb.perf, "GET", route, {
            signal: s,
            reportFailure: mb.eventReports?.failure,
          }),
        readSignal,
      );
      if (!stopped && !disposed && response.status === 200 && isEnvelope(response.body)) {
        storeRows(response.body);
      }
      return response;
    },
    changed: syncChrome,
  });

  /**
   * Hand a filtered answer's rows to the shared store, as the same feed as the list they are
   * rows of. A row read again then replaces the one stored even where GitHub's own update
   * time stands, as when a list an earlier version saved gains its milestones.
   *
   * @param {import("./pulls-panel.js").PullsEnvelope} answer
   */
  function storeRows(answer) {
    for (const raw of answer.rows) {
      if (objects && raw?.type === "pull-request") {
        try {
          objects.put(/** @type {MetabrowserObjectRecord} */ (raw), {
            feed: `pulls-list:${answer.list}`,
            ...(answer.generation !== null ? { generation: answer.generation } : {}),
          });
        } catch {
          // Skip non-canonical rows.
        }
      }
    }
  }

  /** The filtered window and what may be said of it now, or null for the whole list. */
  function filteredView() {
    const shown = filteredPulls.snapshot();
    const ctrl = currentController();
    if (shown === null || ctrl === null) {
      return null;
    }
    const { status, connection, operation, empty } = ctrl.model();
    const { refreshing } = ctrl.listStatus();
    return {
      shown,
      refreshing,
      said: describeFilteredPulls(
        shown,
        {
          refreshing,
          failing: isFailing(connection),
          state: status === "loading" ? null : status,
          operation,
          empty,
        },
        (count) => mb.formatInteger(count),
      ),
    };
  }

  /** @type {Set<() => void>} */
  const filteredListeners = new Set();
  /** What the list host last drew of a filtered window: its rows, and what stands for none. */
  /** @type {Record<string, any>[] | null} */
  let drawnRows = null;
  let drawnEmpty = "";

  /**
   * Tell the list host of a filtered window when what it draws has changed, and not each
   * time the list is checked, which would replace an empty list's button under the focus.
   *
   * @param {NonNullable<ReturnType<typeof filteredView>>} view
   */
  function drawFiltered({ shown, said }) {
    const empty = JSON.stringify([said.freshness, said.empty]);
    if (shown.rows === drawnRows && empty === drawnEmpty) {
      return;
    }
    drawnRows = shown.rows;
    drawnEmpty = empty;
    for (const listener of [...filteredListeners]) {
      try {
        listener();
      } catch (error) {
        console.error("pulls filtered collection subscriber error", error);
      }
    }
  }

  /** Retell relative ages in place across mounted wide rows once per wall-clock minute. */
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

  /**
   * Load cached repository label colors once uncolored labels appear. Aborts cleanly on
   * disposal and retries on subsequent controller updates if a transient error or initial
   * `state: "absent"` occurred.
   */
  function ensureLabelColors() {
    if (labelsLoaded || labelsInFlight || suspended || stopped || disposed || !mb.objects) {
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
        if (
          suspended ||
          stopped ||
          disposed ||
          answer.status !== 200 ||
          !answer.body ||
          typeof answer.body !== "object"
        ) {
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
          isVisible: () => !suspended && document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            if (suspended || stopped || disposed) {
              return;
            }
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
          isVisible: () => !suspended && document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            if (suspended || stopped || disposed) {
              return;
            }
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
  /** @type {import("./pulls-panel.js").ActivePullsPanel | null} */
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
  /** @type {(MetabrowserObjectListHandle & {suspend?: () => void, resume?: () => void}) | null} */
  let listHandle = null;
  /** @type {ReturnType<typeof mountListToolbar> | null} */
  let toolbar = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let unsubListFacets = null;
  /** @type {(MetabrowserCollectionSource & {pause(): void, resume(): void}) | null} */
  let collectionSource = null;
  const operationalStatus =
    typeof mb.mountOperationalStatus === "function"
      ? mb.mountOperationalStatus(statusHost, {
          scope: "pulls.page",
          activate: () => {
            if (suspended || stopped || disposed) {
              return;
            }
            const ctrl = currentController();
            if (!ctrl) {
              return;
            }
            const { connection } = ctrl.model();
            if ((filteredPulls.snapshot()?.failure ?? null) !== null) {
              // The failure on screen is the filtered window's own, whatever the list says
              // (`describeFilteredPulls`). One Retry reads it again, and the list too where
              // its own refresh failed.
              filteredPulls.retry();
              if (isFailing(connection) && connection?.action !== "reset_data") {
                void ctrl.refresh();
              }
            } else if (connection?.action === "reset_data") {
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
    if (suspended || stopped || disposed || (!pageRowLines && !pageRowReadiness)) {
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
    scheduleTopPullsWarmup(mounted);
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

  /** Sync header counts, filter tabs, toolbar facets, and footer scroll pagination sentinel. @param {{cancelSearch?: boolean}} [opts] */
  function syncChrome(opts = {}) {
    if (suspended || stopped || disposed) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const model = ctrl.model();
    const filtered = filteredView();
    if (filtered === null && pageQuery.state !== model.filter && VALID_FILTERS.has(model.filter)) {
      pageQuery = {
        ...pageQuery,
        state: /** @type {import("./github-list-chrome.js").ListStateFilter} */ (model.filter),
      };
    }
    // The list's own answers are the newest; the window's stand in until it has one.
    const answer = filtered?.shown.answer ?? null;
    toolbar?.sync(pageQuery, ctrl.facets?.() ?? answer?.facets ?? {}, {
      cancelSearch: opts.cancelSearch === true,
    });
    root.dataset.density = pageQuery.density;

    operationalStatus?.update(filtered === null ? model.operation : filtered.said.operation);
    advisoryEl.textContent = model.advisory ?? "";
    advisoryEl.hidden = model.advisory === null;
    const repo = repositoryName(ctrl.source() ?? model.github);
    if (repo !== null) {
      viewState.repoName = repo;
    }
    if (headerFrame !== null) {
      headerFrame.update({ eyebrowHtml: repoEyebrowHtml(viewState.repoName) });
      const hasFilters = hasActiveListFilters("pull", pageQuery);
      const line =
        filtered === null
          ? {
              entity: /** @type {const} */ ("pull"),
              count: null,
              refreshing:
                model.connection?.refreshing === true || model.connection?.state === "working",
              replacing: false,
            }
          : {
              entity: /** @type {const} */ ("pull"),
              count: hasFilters ? filtered.said.count : null,
              refreshing: filtered.refreshing,
              replacing: filtered.said.replacing,
            };
      const lineKey = JSON.stringify(line);
      if (lineKey !== lastHeaderLineKey) {
        lastHeaderLineKey = lineKey;
        renderListHeaderLine(headerFrame.slots.line, line, mb, doc);
      }
      filterTabs?.sync(
        filtered === null ? model.filter : pageQuery.state,
        model.filterTotals ?? answer?.filter_totals ?? null,
      );
    }
    if (filtered !== null) {
      drawFiltered(filtered);
    }
    const { canLoadMore, loadingMore } = filtered === null ? model : filtered.said;
    const readyCanLoadMore = listHandle !== null && canLoadMore;
    const filterTotal =
      model.filter === "open"
        ? (model.filterTotals?.open ?? null)
        : model.filter === "closed"
          ? (model.filterTotals?.closed ?? null)
          : (model.filterTotals?.all ?? null);
    const unfilteredReadFailure =
      filtered === null &&
      listHandle !== null &&
      model.rows.length > 0 &&
      model.connection?.state === "unavailable" &&
      (filterTotal === null || model.rows.length < filterTotal);
    const footError =
      readyCanLoadMore && filtered !== null
        ? filtered.shown.failure
        : unfilteredReadFailure
          ? model.connection?.summary || "Could not read the next page."
          : null;
    shell.syncLoadMore(readyCanLoadMore || unfilteredReadFailure, loadingMore, footError);
    retellAges();
    requestVisibleFacets();
    ensureLabelColors();
  }

  /** @param {{sync?: boolean}} [opts] */
  function bindController(opts = {}) {
    unsubController?.();
    detachSurface?.();
    unsubController = null;
    detachSurface = null;
    const ctrl = currentController();
    if (ctrl !== null) {
      detachSurface = ctrl.attachSurface();
      unsubController = ctrl.subscribe(() => {
        filteredPulls.follow(ctrl.catalog());
        syncChrome();
      });
    }
    filteredPulls.follow(ctrl?.catalog());
    if (opts.sync !== false) {
      syncChrome();
    }
  }

  /** Show the rows of the page's query: a window of its own, or the controller's list. */
  function openPageQuery() {
    if (hasCustomServerQuery("pull", pageQuery)) {
      filteredPulls.open(pageQuery);
    } else {
      filteredPulls.close();
      drawnRows = null;
    }
  }

  /** @param {import("./github-list-chrome.js").ListQueryState} nextQuery @param {{fromAddress?: boolean, cancelSearch?: boolean}} [opts] */
  function applyPullsQuery(nextQuery, opts = {}) {
    if (suspended || stopped || disposed) {
      return;
    }
    pageQuery = { ...nextQuery, labels: [...nextQuery.labels] };
    root.dataset.density = pageQuery.density;
    listHandle?.setDensity?.(pageQuery.density === "compact" ? "compact" : "default");
    if (!opts.fromAddress) {
      syncPullsLocationQuery(pageQuery);
    }
    openPageQuery();
    // Keep `url.state === page.state === sidebar.state` even when a filtered window is active.
    if (currentController()?.model().filter !== pageQuery.state) {
      if (standalone !== null) {
        userChangedFilterInStandalone = true;
      }
      currentController()?.setFilter(pageQuery.state, { fromAddress: true });
    }
    syncChrome({ cancelSearch: opts.fromAddress === true || opts.cancelSearch === true });
    listHandle?.sync();
  }

  /**
   * Reconcile page ownership with the current Pulls sidebar panel (on live change or resume).
   *
   * @param {import("./pulls-panel.js").ActivePullsPanel | null} nextPanel
   * @param {{rebind?: boolean}} [opts]
   */
  function applyActivePanel(nextPanel, opts = {}) {
    const rebind = opts.rebind !== false;
    if (nextPanel !== null && standalone !== null) {
      const chosenFilter = userChangedFilterInStandalone
        ? standalone.controller.model().filter
        : pageQuery.state;
      standalone.dispose();
      standalone = null;
      userChangedFilterInStandalone = false;
      activeSession = nextPanel;
      if (nextPanel.controller.model().filter !== chosenFilter) {
        nextPanel.controller.setFilter(chosenFilter, { fromAddress: true });
      }
      if (rebind) {
        bindController();
        notifyControllerChanged();
        listHandle?.sync();
      }
    } else if (nextPanel !== null && nextPanel !== activeSession) {
      activeSession = nextPanel;
      if (rebind) {
        bindController();
        notifyControllerChanged();
        listHandle?.sync();
      }
    } else if (nextPanel === null && activeSession !== null) {
      const preservedFilter = activeSession.controller.model().filter;
      activeSession = null;
      standalone = createStandalonePullsSession(mb, preservedFilter, {
        retellAges,
        statusScan: (scan, endedAt) => pageRowReadiness?.scanned(scan, endedAt),
      });
      if (rebind) {
        bindController();
        notifyControllerChanged();
        listHandle?.sync();
      }
    }
  }

  const unsubActivePanel = subscribeActivePullsPanel((next) => {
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
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener(
        "popstate",
        () => {
          if (suspended || stopped || disposed || window.location.pathname !== "/pulls") {
            return;
          }
          const nextQuery = parseListQueryFromSearch("pull", window.location.search);
          applyPullsQuery(nextQuery, { fromAddress: true });
        },
        { signal: sessionSignal },
      );
    }
    if (typeof listHost.addEventListener === "function") {
      listHost.addEventListener(
        "pointerdown",
        (event) => {
          if (suspended || stopped || disposed) {
            return;
          }
          const num = pullNumberFromTarget(event.target);
          if (num === null) {
            return;
          }
          clearHoverPrefetch();
          warmPullIntent(num, sessionSignal);
          warmup?.pauseForNavigation?.("pulls-page-row-intent");
        },
        { passive: true, signal: sessionSignal },
      );
      listHost.addEventListener(
        "pointerover",
        (event) => {
          if (suspended || stopped || disposed) {
            return;
          }
          const num = pullNumberFromTarget(event.target);
          if (num === null) {
            return;
          }
          clearHoverPrefetch();
          hoverPrefetchTimer = setTimeout(() => {
            hoverPrefetchTimer = null;
            if (!suspended && !stopped && !disposed) {
              warmPullIntent(num, sessionSignal);
            }
          }, PULL_HOVER_PREFETCH_MS);
        },
        { passive: true, signal: sessionSignal },
      );
      listHost.addEventListener("pointerout", clearHoverPrefetch, {
        passive: true,
        signal: sessionSignal,
      });
    }
  }

  function attachListSessionListeners() {
    if (!listHandle || suspended || stopped || disposed) {
      return;
    }
    unsubListFacets?.();
    unsubListFacets = collectionHandle.subscribe(() => {
      requestVisibleFacets();
    });
    scrollRoot?.addEventListener(
      "scroll",
      () => {
        requestVisibleFacets();
      },
      { passive: true, signal: sessionAbort.signal },
    );
  }

  attachSessionListeners();
  startAgeTimer();

  toolbar = mountListToolbar(toolbarHost, {
    entity: "pull",
    query: pageQuery,
    facets: currentController()?.facets?.() ?? {},
    mb,
    onChange(nextQuery) {
      applyPullsQuery(nextQuery);
    },
  });

  // Told of the list before it opens, so a page opened over a list already read asks once.
  filteredPulls.follow(currentController()?.catalog());
  openPageQuery();
  bindController();

  // Mount SDK view-header frame and shared object list asynchronously.
  const iconEl = pullStateIcon("open", { named: false });
  const iconHtml = iconEl.outerHTML ?? "";

  const headerReady =
    typeof mb.mountViewHeaderFrame === "function"
      ? mb
          .mountViewHeaderFrame(headerHost, {
            eyebrowHtml: repoEyebrowHtml(viewState.repoName),
            iconHtml,
            title: "Pull requests",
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
            if (!suspended) {
              syncChrome();
            }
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
        /** @type {MetabrowserObjectRecord[] | undefined} */ (filteredPulls.snapshot()?.rows) ??
        collectionSource?.rows() ??
        [],
      freshness: () => filteredView()?.said.freshness ?? collectionSource?.freshness() ?? "pending",
      more: () => {
        if (filteredPulls.snapshot() === null) {
          return collectionSource?.more?.() ?? Promise.resolve();
        }
        filteredPulls.more();
        return Promise.resolve();
      },
      refresh: () => collectionSource?.refresh?.() ?? Promise.resolve(),
      subscribe: (/** @type {() => void} */ listener) => {
        const unsubBase =
          collectionSource?.subscribe(() => {
            // A filtered window tells the host itself (`drawFiltered`).
            if (filteredPulls.snapshot() === null) {
              listener();
            }
          }) ?? (() => {});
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
            // (`describePulls`), or what may be said of a filter's, with Clear filters where
            // that would bring rows, and nothing where operational status explains a failure.
            renderEmpty(emptyContainer) {
              const filtered = filteredView();
              const { text, clear } = filtered?.said.empty ?? {
                text: (filtered === null ? currentController()?.model().empty : null) ?? "",
                clear: false,
              };
              renderListPageEmpty(emptyContainer, doc, {
                text,
                canClearFilters: clear,
                onClearFilters() {
                  const defaults = defaultListQuery("pull");
                  applyPullsQuery(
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
            state: viewState,
            onActivate(object) {
              if (suspended || stopped || disposed) {
                return;
              }
              warmup?.pauseForNavigation?.("pulls-page-row-open");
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
              // Register after `mountList`'s own listeners so mounted `.mb-object-item` nodes
              // reflect the latest collection snapshot and scroll window before requesting facets.
              attachListSessionListeners();
              requestVisibleFacets();
            }
          })
          .catch((error) => {
            console.error("Failed to mount /pulls object list", error);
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
    const nextQuery = parseListQueryFromSearch("pull", window.location?.search ?? "");
    return JSON.stringify(nextQuery) !== JSON.stringify(pageQuery);
  }

  /** Pause active listeners, timers, and subscriptions while retaining rendered DOM and query state. */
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
    warmup?.cancelScope?.("page:pulls");
    clearAgeTimer();
    toolbar?.suspend?.();
    unsubListFacets?.();
    unsubListFacets = null;
    unsubController?.();
    unsubController = null;
    detachSurface?.();
    detachSurface = null;
    collectionSource?.pause?.();
    listHandle?.suspend?.();
    const source = currentController()?.source() ?? null;
    pageRowLines?.want([], source);
    pageRowReadiness?.want([], source);
    standalone?.pause();
  }

  /**
   * Resume a retained `/pulls` surface, reconciling URL query params against `pageQuery`.
   *
   * @param {Record<string, unknown>} [_resumeCtx]
   */
  function resume(_resumeCtx) {
    if (!suspended || stopped || disposed) {
      return;
    }
    suspended = false;
    sessionAbort = new AbortController();
    attachSessionListeners();
    startAgeTimer();
    toolbar?.resume?.();
    applyActivePanel(getActivePullsPanel(), { rebind: false });
    standalone?.resume();
    const nextQuery = parseListQueryFromSearch(
      "pull",
      typeof window !== "undefined" && typeof window.location?.search === "string"
        ? window.location.search
        : "",
    );
    const changed = JSON.stringify(nextQuery) !== JSON.stringify(pageQuery);
    collectionSource?.resume?.();
    listHandle?.resume?.();
    attachListSessionListeners();
    bindController({ sync: !changed });
    if (changed) {
      applyPullsQuery(nextQuery, { fromAddress: true });
      if (scrollRoot) {
        scrollRoot.scrollTop = 0;
      }
    } else if (currentController()?.model().filter !== pageQuery.state) {
      applyPullsQuery(nextQuery, { fromAddress: true });
    } else {
      toolbar?.sync(pageQuery, undefined, { cancelSearch: true });
      retellAges();
      listHandle?.sync();
      requestVisibleFacets();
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
    toolbar?.cancelPending?.();
    unsubActivePanel();
    unsubListFacets?.();
    unsubListFacets = null;
    unsubController?.();
    unsubController = null;
    detachSurface?.();
    detachSurface = null;
    pageRowLines?.dispose();
    pageRowReadiness?.dispose();
    filteredPulls.close();
    filteredListeners.clear();
    collectionSource?.release?.();
    standalone?.dispose();
    standalone = null;
    controllerChangeListeners.clear();
  }

  return Object.freeze({
    ready,
    queryChanged,
    suspend,
    resume,
    /** Sync sidebar Open/Closed/All toggle into the mounted `/pulls` query without dropping filters. */
    applyStateFromSidebar(/** @type {string} */ state) {
      if (suspended || stopped || disposed || !VALID_FILTERS.has(state)) {
        return false;
      }
      const nextState = /** @type {import("./github-list-chrome.js").ListStateFilter} */ (state);
      applyPullsQuery({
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
      if (typeof window !== "undefined" && window.location?.pathname === "/pulls") {
        const nextQuery = parseListQueryFromSearch("pull", window.location.search ?? "");
        if (JSON.stringify(nextQuery) !== JSON.stringify(pageQuery)) {
          applyPullsQuery(nextQuery, { fromAddress: true });
        } else {
          toolbar?.sync(pageQuery, undefined, { cancelSearch: true });
        }
      }
      listHandle?.sync();
      requestVisibleFacets();
    },
    cancelPending,
    dispose() {
      if (disposed) {
        return;
      }
      suspend();
      disposed = true;
      cancelPending();
      filteredPulls.close();
      filteredListeners.clear();
      standalone?.dispose();
      standalone = null;
      toolbar?.dispose();
      operationalStatus?.dispose();
      listHandle?.dispose();
      collectionSource?.release?.();
      shell.dispose();
      headerFrame?.dispose();
      root.remove();
    },
  });
}
