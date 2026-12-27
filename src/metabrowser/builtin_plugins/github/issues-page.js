// The `/issues` wide-row collection page and `mb.objects` issue bindings.
//
// Registers the `issue` object type, the shared `issues` collection, and the
// `("issue", "wide-row")` view (`describeIssueWideRow` + `paintIssueWideRow`) on
// `mb.objects`. Mounted at `/issues` inside the SDK view-header frame
// (`mb.mountViewHeaderFrame`) on `mb.objects.mountList`, using the shared faceted filter,
// search, sort, and density toolbar (`github-list-chrome.js`).

import {
  createListStateTabs,
  defaultListQuery,
  formatListPageHref,
  hasActiveListFilters,
  mountListToolbar,
  parseListQueryFromSearch,
  partitionRowLabels,
  renderAssigneeStack,
  renderCommentCount,
  renderMilestonePill,
  renderSubIssuesCue,
} from "./github-list-chrome.js";
import { displayIssueState, ISSUE_STATES, issueStateIcon } from "./issue-state.js";
import {
  createIssuesController,
  getActiveIssuesPanel,
  ISSUE_PREFETCH_TOP_ROWS,
  issuesRequest,
  subscribeActiveIssuesPanel,
} from "./issues-panel.js";
import { avatarUrl, labelChip, labelColorProperties, tipWhenCut } from "./pull-page.js";
import { repositoryName } from "./pulls-panel.js";

const VALID_ISSUE_STATES = new Set(["open", "closed"]);
const VALID_FILTERS = new Set(["open", "closed", "all"]);
const SAFE_ISSUE_HREF_RE = /^\/issue\/[1-9][0-9]{0,9}(?:$|[?#])/;
const ISSUE_TYPE_COLOR_RE = /^[a-z][a-z0-9_-]{0,31}$/i;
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

/** @param {unknown} value */
function nonEmptyString(value) {
  return typeof value === "string" && value.length > 0 ? value : null;
}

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
  const state = displayIssueState(object);
  const actor = object.actor && typeof object.actor === "object" ? object.actor : null;
  const login = nonEmptyString(actor?.login);
  const name = nonEmptyString(actor?.name) ?? login ?? "ghost";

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
    const rawColor =
      entry && typeof entry === "object" && typeof entry.color === "string" ? entry.color : null;
    const color =
      rawColor !== null && /^[0-9a-fA-F]{6}$/.test(rawColor) ? rawColor.toLowerCase() : null;
    const tip =
      entry && typeof entry === "object" && typeof entry.description === "string"
        ? entry.description
        : null;
    return [
      {
        name: labelName,
        color,
        style: color !== null ? labelColorProperties(color) : null,
        tip,
      },
    ];
  });

  const rawType =
    object.issue_type && typeof object.issue_type === "object" ? object.issue_type : null;
  const rawTypeColor =
    rawType && typeof rawType.color === "string" && ISSUE_TYPE_COLOR_RE.test(rawType.color)
      ? rawType.color.toLowerCase()
      : null;
  const issueType =
    rawType && typeof rawType.name === "string" && rawType.name.length > 0
      ? {
          name: rawType.name,
          color: rawTypeColor,
          description: typeof rawType.description === "string" ? rawType.description : null,
        }
      : null;

  const rawMilestone =
    object.milestone && typeof object.milestone === "object" ? object.milestone : null;
  const milestone = nonEmptyString(rawMilestone?.title);

  const rawSub =
    object.sub_issues && typeof object.sub_issues === "object" ? object.sub_issues : null;
  const subIssues =
    rawSub && typeof rawSub.total === "number" && rawSub.total > 0
      ? {
          total: rawSub.total,
          completed: typeof rawSub.completed === "number" ? rawSub.completed : 0,
          percent_completed:
            typeof rawSub.percent_completed === "number" ? rawSub.percent_completed : 0,
        }
      : null;

  const isClosed = state !== "open";
  const ageTimestamp =
    isClosed && typeof object.closed_at === "string"
      ? object.closed_at
      : typeof object.created_at === "string"
        ? object.created_at
        : typeof object.updated_at === "string"
          ? object.updated_at
          : null;

  return {
    number: object.number,
    href: safeIssueHref(object.href, object.number),
    state,
    stateLabel: ISSUE_STATES[state].label,
    title: typeof object.title === "string" ? object.title : "",
    author: {
      name,
      login,
      avatarUrl: avatarUrl(actor?.avatar_url),
      isBot: actor?.is_bot === true,
      contributorId: nonEmptyString(actor?.contributor_id),
    },
    issueType,
    labels,
    assignees: Array.isArray(object.assignees) ? object.assignees : [],
    milestone,
    subIssues,
    commentsCount: typeof object.comments_count === "number" ? object.comments_count : 0,
    reactionsCount: typeof object.reactions_count === "number" ? object.reactions_count : 0,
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

  const numberEl = doc.createElement("span");
  numberEl.className = "github-issue-wide-number";
  const titleText = doc.createElement("span");
  titleText.className = "github-issue-wide-title-text";
  tipWhenCut(titleText, listening.signal);
  const typePill = doc.createElement("span");
  typePill.className = "github-issue-type-pill";
  typePill.hidden = true;
  const labelsEl = doc.createElement("span");
  labelsEl.className = "github-pull-wide-labels";
  frame.slots.title.replaceChildren(numberEl, titleText, typePill, labelsEl);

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
  frame.slots.meta.replaceChildren(authorHost, milestoneHost, subIssuesHost, ageHost);

  const assigneesHost = doc.createElement("span");
  assigneesHost.className = "github-assignee-stack";
  assigneesHost.hidden = true;
  const commentsHost = doc.createElement("span");
  commentsHost.className = "github-comment-count";
  commentsHost.hidden = true;
  frame.slots.trail.replaceChildren(assigneesHost, commentsHost);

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
        const prefix = doc.createElement("span");
        prefix.className = "github-age-verb";
        prefix.textContent = `${desc.ageVerb} `;
        const ageEl = mb.ageLabel(epoch);
        ageEl.setAttribute("data-age-at", String(epoch));
        ageHost.replaceChildren(prefix, ageEl);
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
      renderCommentCount(commentsHost, desc.commentsCount, doc, mb);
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
 * @returns {MetabrowserCollectionSource}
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
      if (m.rows.length === 0 && (m.state === "pending" || m.refreshing)) {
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
 * Render issue count summary and refreshing status into `view-header-line`.
 *
 * @param {HTMLElement} lineSlot
 * @param {ReturnType<ReturnType<typeof createIssuesController>["model"]>} model
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 */
function renderIssuesHeaderLine(lineSlot, model, mb, doc) {
  /** @type {Node[]} */
  const nodes = [];
  const hasFilters = hasActiveListFilters("issue", model.query);
  // Matches among issues not all saved are a lower bound, and none of them is no count.
  const bound = hasFilters && !model.whole;
  const displayCount = hasFilters
    ? bound && model.matched === 0
      ? null
      : model.matched
    : (model.total ?? model.matched);
  if (typeof displayCount === "number" && model.state !== "absent") {
    const item = doc.createElement("span");
    item.className = "view-header-item";
    const label = hasFilters
      ? displayCount === 1 && !bound
        ? " matching issue"
        : " matching issues"
      : displayCount === 1
        ? " issue"
        : " issues";
    const plus = bound ? "+" : "";
    if (typeof mb.countPartsNodes === "function") {
      item.append(
        ...mb.countPartsNodes([{ number: `${mb.formatInteger(displayCount)}${plus}` }, label]),
      );
    } else {
      item.textContent = `${displayCount}${plus}${label}`;
    }
    nodes.push(item);
  }
  if (model.refreshing) {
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
 * Mount the `/issues` wide-row collection page in *container*.
 *
 * @param {HTMLElement} container
 * @param {Record<string, any>} _ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountIssuesPage(container, _ctx, mb) {
  registerIssueObjects(mb);

  const doc = container.ownerDocument;
  const root = doc.createElement("div");
  root.className = "github-pulls-page github-issues-page";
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
  const scrollRoot =
    /** @type {HTMLElement | null} */ (container.closest?.("#preview-pane")) ?? container;
  let disposed = false;
  let agedIn = Math.floor(Date.now() / AGE_RETELL_MS);

  const initialQuery = parseListQueryFromSearch(
    "issue",
    typeof window !== "undefined" && typeof window.location?.search === "string"
      ? window.location.search
      : "",
  );

  // Page-owned controller drives full faceted/sorted SQLite queries on `/issues`.
  const controller = createIssuesController(
    {
      objects: mb.objects ?? null,
      savedData: mb.savedGitHubData ?? null,
      request: issuesRequest(mb, signal),
      schedule: (fn, delayMs) => window.setTimeout(fn, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => document.visibilityState === "visible",
      isOnline: () =>
        window.navigator?.onLine !== false &&
        /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
      formatInteger: (value) =>
        typeof mb.formatInteger === "function" ? mb.formatInteger(value) : String(value),
      onFilterChanged: () => syncIssuesLocation(controller.query()),
    },
    { query: initialQuery },
  );

  // Register `"page"` (never `"issues"`, which belongs exclusively to the sidebar panel)
  // so leaving `/issues` never deletes the sidebar tab's Refresh handler.
  const releaseRefresh = mb.objects
    ? mb.objects.registerRefreshPart("page", () => controller.refresh())
    : () => {};

  const operationalStatus =
    typeof mb.mountOperationalStatus === "function"
      ? mb.mountOperationalStatus(statusHost, {
          scope: "issues.page",
          activate: () => void controller.retry(),
          restoreFocus() {
            root.focus?.({ preventScroll: true });
          },
        })
      : null;

  const loadMoreBtn = doc.createElement("button");
  loadMoreBtn.type = "button";
  loadMoreBtn.className = "btn github-pulls-load-more";
  loadMoreBtn.textContent = "Load more issues";
  loadMoreBtn.hidden = true;
  loadMoreBtn.addEventListener("click", () => {
    void controller.reachedEnd();
  });
  footHost.hidden = true;
  footHost.replaceChildren(loadMoreBtn);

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
  /** @type {MetabrowserObjectListHandle | null} */
  let listHandle = null;
  /** @type {string | null} */
  let lastHeaderLineKey = null;

  const toolbar = mountListToolbar(toolbarHost, {
    entity: "issue",
    query: initialQuery,
    facets: {},
    mb,
    onChange(nextQuery) {
      root.dataset.density = nextQuery.density;
      listHandle?.setDensity?.(nextQuery.density === "compact" ? "compact" : "default");
      controller.setQuery(nextQuery);
      syncIssuesLocation(nextQuery);
      listHandle?.sync();
    },
  });
  root.dataset.density = initialQuery.density;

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

  function syncChrome() {
    if (disposed) {
      return;
    }
    const model = controller.model();
    operationalStatus?.update(model.operation);
    advisoryEl.textContent = model.advisory ?? "";
    advisoryEl.hidden = model.advisory === null;
    toolbar.sync(model.query, model.facets);
    root.dataset.density = model.query.density;

    const repo = repositoryName(model.source);
    if (repo !== null) {
      repoName = repo;
    }
    if (headerFrame !== null) {
      const eyebrowHtml = repoName
        ? `<span class="file-header-path">${mb.escapeHtml(repoName)}</span>`
        : "";
      headerFrame.update({ eyebrowHtml });
      const lineKey = JSON.stringify([
        model.state,
        model.total,
        model.matched,
        model.whole,
        model.refreshing,
        hasActiveListFilters("issue", model.query),
      ]);
      if (lineKey !== lastHeaderLineKey) {
        lastHeaderLineKey = lineKey;
        renderIssuesHeaderLine(headerFrame.slots.line, model, mb, doc);
      }
      filterTabs?.sync(model.query.state, model.filterTotals);
    }

    if (model.canLoadMore) {
      footHost.hidden = false;
      loadMoreBtn.hidden = false;
      loadMoreBtn.disabled = false;
    } else if (model.loadingMore) {
      footHost.hidden = false;
      loadMoreBtn.hidden = false;
      loadMoreBtn.disabled = true;
    } else {
      footHost.hidden = true;
      loadMoreBtn.hidden = true;
    }
    retellAges();
    if (model.rows.length > 0) {
      queuePagePrefetch(model.rows);
    }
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
    controller.prefetchVisible(ordered);
  }

  document.addEventListener("visibilitychange", () => controller.onVisibility(), { signal });
  const unsubController = controller.subscribe(syncChrome);
  controller.start({ shown: true });

  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    const onConnectivity = () => controller.onConnectivityChange();
    window.addEventListener("online", onConnectivity, { signal });
    window.addEventListener("offline", onConnectivity, { signal });
    window.addEventListener("metabrowser:connectivity", onConnectivity, { signal });
    window.addEventListener(
      "popstate",
      () => {
        if (disposed || window.location.pathname !== "/issues") {
          return;
        }
        const nextQuery = parseListQueryFromSearch("issue", window.location.search);
        root.dataset.density = nextQuery.density;
        listHandle?.setDensity?.(nextQuery.density === "compact" ? "compact" : "default");
        controller.setQuery(nextQuery, { fromAddress: true });
      },
      { signal },
    );
  }

  const ageTimer =
    typeof window !== "undefined" && typeof window.setInterval === "function"
      ? window.setInterval(retellAges, AGE_RETELL_MS)
      : null;

  const iconHtml = issueStateIcon("open", { named: false }).outerHTML ?? "";
  const headerReady =
    typeof mb.mountViewHeaderFrame === "function"
      ? mb
          .mountViewHeaderFrame(headerHost, {
            eyebrowHtml: repoName
              ? `<span class="file-header-path">${mb.escapeHtml(repoName)}</span>`
              : "",
            iconHtml,
            title: "Issues",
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
                (nextState) => {
                  controller.setFilter(nextState);
                  syncIssuesLocation(controller.query());
                },
                mb,
                "data-issues-filter",
              );
              frame.slots.tabs.replaceChildren(...filterTabs.nodes);
            }
            if (typeof mb.mountCounterpart === "function") {
              void mb.mountCounterpart(frame.slots.end, "/issues");
            }
            syncChrome();
          })
          .catch((error) => {
            console.error("Failed to mount /issues header frame", error);
          })
      : Promise.resolve();

  const collectionSource = createIssuesCollectionSource(() => controller);
  const collectionHandle = /** @type {MetabrowserCollectionHandle} */ (
    Object.freeze({
      ref: { name: "issues" },
      rows: () => collectionSource.rows(),
      freshness: () => collectionSource.freshness(),
      more: () => collectionSource.more?.() ?? Promise.resolve(),
      refresh: () => collectionSource.refresh?.() ?? Promise.resolve(),
      subscribe: (/** @type {() => void} */ listener) => collectionSource.subscribe(listener),
      release: () => collectionSource.release?.(),
    })
  );

  if (scrollRoot && typeof scrollRoot.addEventListener === "function") {
    scrollRoot.addEventListener(
      "scroll",
      () => {
        if (!disposed) {
          const rows = controller.rows();
          if (rows.length > 0) {
            queuePagePrefetch(rows);
          }
        }
      },
      { passive: true, signal },
    );
  }

  const listReady =
    mb.objects && typeof mb.objects.mountList === "function"
      ? mb.objects
          .mountList(listHost, {
            collection: collectionHandle,
            shape: "wide-row",
            density: initialQuery.density === "compact" ? "compact" : "default",
            activation: "enter",
            windowed: true,
            scrollRoot,
            ariaLabel: "Issues",
            emptyText: "No issues match this filter.",
            renderEmpty(emptyContainer) {
              const model = controller.model();
              if (model.operation !== null && !model.empty.canClearFilters) {
                emptyContainer.replaceChildren();
                return;
              }
              const wrap = doc.createElement("div");
              wrap.className = "github-pulls-empty";
              const msg = doc.createElement("p");
              msg.textContent =
                model.state === "pending" || model.refreshing
                  ? "Fetching issues…"
                  : model.empty.text;
              wrap.append(msg);
              if (model.empty.canClearFilters) {
                const btn = doc.createElement("button");
                btn.type = "button";
                btn.className = "btn";
                btn.textContent = "Clear filters";
                btn.addEventListener("click", () => {
                  const defaults = defaultListQuery("issue");
                  const next = {
                    ...defaults,
                    state: model.query.state,
                    density: model.query.density,
                  };
                  controller.setQuery(next);
                  syncIssuesLocation(next);
                });
                wrap.append(btn);
              }
              emptyContainer.replaceChildren(wrap);
            },
            onActivate(object) {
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
                const repo = repositoryName(controller.source());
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
            if (disposed) {
              handle.dispose();
              return;
            }
            listHandle = handle;
            handle.setDensity?.(controller.query().density === "compact" ? "compact" : "default");
          })
          .catch((error) => {
            console.error("Failed to mount /issues object list", error);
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
      releaseRefresh();
      unsubController();
      toolbar.dispose();
      operationalStatus?.dispose();
      listHandle?.dispose();
      collectionSource.release?.();
      headerFrame?.dispose();
      controller.dispose();
      root.remove();
    },
  });
}

export { defaultListQuery };
