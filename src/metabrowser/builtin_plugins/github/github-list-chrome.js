// Shared GitHub list chrome for `/issues`, `/pulls`, and their sidebar panels.
//
// Owns the canonical filter/sort/density query grammar & URL sync, debounced search bar,
// Open/Closed/All `.tab-btn` tabs with tabular counts, `mb.filterControls` faceted menus
// (Author, Labels, Assignees, Milestones, Type/Reviews, Sort, Density), label overflow
// capping (+N), stacked assignee avatars, comment/milestone/sub-issue cues, and truthful
// empty-state descriptions.

import { avatarUrl } from "./pull-page.js";

/**
 * @typedef {"issue" | "pull"} ListEntity
 * @typedef {"open" | "closed" | "all"} ListStateFilter
 * @typedef {"created" | "updated" | "comments" | "reactions"} ListSortField
 * @typedef {"desc" | "asc"} ListSortOrder
 * @typedef {"comfortable" | "compact"} ListDensity
 *
 * @typedef {{
 *   state: ListStateFilter,
 *   substate: string | null,
 *   q: string,
 *   author: string | null,
 *   labels: string[],
 *   assignee: string | null,
 *   milestone: string | null,
 *   type: string | null,
 *   review: string | null,
 *   sort: ListSortField,
 *   order: ListSortOrder,
 *   density: ListDensity,
 * }} ListQueryState
 *
 * @typedef {{
 *   authors?: string[],
 *   labels?: Array<{name: string, color?: string | null, description?: string | null}>,
 *   assignees?: string[] | null,
 *   milestones?: string[] | null,
 *   types?: Array<{name: string, color?: string | null, description?: string | null}>,
 * }} ListFacets
 */

export const VALID_LIST_STATES = Object.freeze(new Set(["open", "closed", "all"]));
export const VALID_ISSUE_SUBSTATES = Object.freeze(new Set(["completed", "not_planned"]));
export const VALID_PULL_SUBSTATES = Object.freeze(
  new Set(["draft", "ready", "merged", "unmerged"]),
);
export const VALID_REVIEWS = Object.freeze(
  new Set(["approved", "changes_requested", "review_required"]),
);
export const VALID_SORTS = Object.freeze(new Set(["created", "updated", "comments", "reactions"]));
export const VALID_ORDERS = Object.freeze(new Set(["desc", "asc"]));
export const MAX_VISIBLE_ROW_LABELS = 3;
export const MAX_VISIBLE_ASSIGNEES = 3;
const SEARCH_DEBOUNCE_MS = 180;

export const STATE_TABS = Object.freeze([
  { id: /** @type {ListStateFilter} */ ("open"), label: "Open" },
  { id: /** @type {ListStateFilter} */ ("closed"), label: "Closed" },
  { id: /** @type {ListStateFilter} */ ("all"), label: "All" },
]);

const SORT_OPTIONS = Object.freeze([
  { value: "created:desc", label: "Newest" },
  { value: "created:asc", label: "Oldest" },
  { value: "updated:desc", label: "Recently updated" },
  { value: "updated:asc", label: "Least recently updated" },
  { value: "comments:desc", label: "Most commented" },
  { value: "reactions:desc", label: "Most reactions" },
]);

const REVIEW_OPTIONS = Object.freeze([
  { value: "approved", label: "Approved" },
  { value: "changes_requested", label: "Changes requested" },
  { value: "review_required", label: "Review required" },
]);

// Lucide v1.17.0 (ISC; https://lucide.dev) glyphs, matching docs/design-system-icons.md.
const STROKE =
  'viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
  'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';
/** @type {Readonly<Record<string, string>>} */
const GLYPHS = Object.freeze({
  messageSquare: // Lucide `message-square`
  `<svg ${STROKE}><path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/></svg>`,
  milestone: // Lucide `milestone`
  `<svg ${STROKE}><path d="M12 13v8"/><path d="M12 3v3"/><path d="M4 6a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1h13a2 2 0 0 0 1.152-.365l3.424-2.317a1 1 0 0 0 0-1.635l-3.424-2.318A2 2 0 0 0 17 6z"/></svg>`,
  listTodo: // Lucide `list-todo`
  `<svg ${STROKE}><rect x="3" y="5" width="6" height="6" rx="1"/><path d="m3 17 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/></svg>`,
  LIST_CLEAR_GLYPH: // Lucide `x`
  `<svg ${STROKE}><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`,
});

/** @type {Map<string, Element | null>} */
const parsedGlyphs = new Map();

/**
 * Clone a cached Lucide glyph into *doc* (returns null in minimal DOM shims without DOMParser).
 *
 * @param {Document} doc
 * @param {"messageSquare" | "milestone" | "listTodo" | "LIST_CLEAR_GLYPH"} name
 * @returns {Node | null}
 */
function cloneGlyph(doc, name) {
  if (typeof DOMParser === "undefined" || typeof doc.importNode !== "function") {
    return null;
  }
  let shape = parsedGlyphs.get(name);
  if (shape === undefined) {
    const markup = GLYPHS[name] ?? "";
    shape = new DOMParser().parseFromString(markup, "text/html").body.firstElementChild;
    parsedGlyphs.set(name, shape);
  }
  return shape === null ? null : doc.importNode(shape, true);
}

/**
 * Default list query state for *entity*.
 *
 * @param {ListEntity} entity
 * @returns {ListQueryState}
 */
export function defaultListQuery(entity) {
  return {
    state: "open",
    substate: null,
    q: "",
    author: null,
    labels: [],
    assignee: null,
    milestone: null,
    type: null,
    review: null,
    sort: entity === "issue" ? "created" : "updated",
    order: "desc",
    density: "comfortable",
  };
}

/**
 * Parse a browser location search string (`?state=closed&label=bug&...`) into a validated
 * `ListQueryState`. Invalid parameter values fall back safely to defaults.
 *
 * @param {ListEntity} entity
 * @param {string} search
 * @returns {ListQueryState}
 */
export function parseListQueryFromSearch(entity, search) {
  const base = defaultListQuery(entity);
  if (typeof search !== "string" || search.length === 0) {
    return base;
  }
  const params = new URLSearchParams(search);
  const rawState = params.get("state");
  if (rawState !== null && VALID_LIST_STATES.has(rawState)) {
    base.state = /** @type {ListStateFilter} */ (rawState);
  }
  const rawSubstate = params.get("substate");
  const validSubstates = entity === "issue" ? VALID_ISSUE_SUBSTATES : VALID_PULL_SUBSTATES;
  if (rawSubstate !== null && validSubstates.has(rawSubstate)) {
    base.substate = rawSubstate;
  }
  const rawQ = params.get("q");
  if (rawQ !== null && rawQ.trim().length > 0) {
    base.q = rawQ.trim().slice(0, 256);
  }
  const rawAuthor = params.get("author");
  if (rawAuthor !== null && rawAuthor.trim().length > 0) {
    base.author = rawAuthor.trim();
  }
  const seenLabels = new Set();
  for (const label of params.getAll("label")) {
    const cleaned = label.trim();
    const folded = cleaned.toLowerCase();
    if (cleaned.length > 0 && !seenLabels.has(folded) && base.labels.length < 8) {
      seenLabels.add(folded);
      base.labels.push(cleaned);
    }
  }
  const rawAssignee = params.get("assignee");
  if (rawAssignee !== null && rawAssignee.trim().length > 0) {
    base.assignee = rawAssignee.trim();
  }
  const rawMilestone = params.get("milestone");
  if (rawMilestone !== null && rawMilestone.trim().length > 0) {
    base.milestone = rawMilestone.trim();
  }
  if (entity === "issue") {
    const rawType = params.get("type");
    if (rawType !== null && rawType.trim().length > 0) {
      base.type = rawType.trim();
    }
  } else {
    const rawReview = params.get("review");
    if (rawReview !== null && VALID_REVIEWS.has(rawReview)) {
      base.review = rawReview;
    }
  }
  const rawSort = params.get("sort");
  if (rawSort !== null && VALID_SORTS.has(rawSort)) {
    base.sort = /** @type {ListSortField} */ (rawSort);
  }
  const rawOrder = params.get("order");
  if (rawOrder !== null && VALID_ORDERS.has(rawOrder)) {
    base.order = /** @type {ListSortOrder} */ (rawOrder);
  }
  const rawDensity = params.get("density");
  if (rawDensity === "compact" || rawDensity === "comfortable") {
    base.density = rawDensity;
  }
  return base;
}

/**
 * Whether any facet, search, or substate filter is active (excluding state tab and density).
 *
 * @param {ListEntity} entity
 * @param {ListQueryState} query
 */
export function hasActiveListFilters(entity, query) {
  return Boolean(
    query.substate !== null ||
      query.q.trim().length > 0 ||
      query.author !== null ||
      query.labels.length > 0 ||
      query.assignee !== null ||
      query.milestone !== null ||
      (entity === "issue" ? query.type !== null : query.review !== null),
  );
}

/**
 * Whether the query diverges from the default server order or carries active filters.
 *
 * @param {ListEntity} entity
 * @param {ListQueryState} query
 */
export function hasCustomServerQuery(entity, query) {
  const defaults = defaultListQuery(entity);
  return (
    hasActiveListFilters(entity, query) ||
    query.sort !== defaults.sort ||
    query.order !== defaults.order
  );
}

/**
 * Build API query parameters for `GET /api/plugin/github/issues` or `/pulls`.
 *
 * @param {ListEntity} entity
 * @param {ListQueryState} query
 * @param {{limit?: number, after?: string | number | null}} [options]
 * @returns {URLSearchParams}
 */
export function formatListQueryParams(entity, query, options = {}) {
  const params = new URLSearchParams();
  params.set("state", query.state);
  if (query.substate !== null) {
    params.set("substate", query.substate);
  }
  const trimmedQ = query.q.trim();
  if (trimmedQ.length > 0) {
    params.set("q", trimmedQ);
    if (entity === "pull") {
      // Explicit window mode so PR search runs filtered SQLite queries instead of Quick Search.
      params.set("mode", "window");
    }
  }
  if (query.author !== null) {
    params.set("author", query.author);
  }
  for (const label of query.labels) {
    params.append("label", label);
  }
  if (query.assignee !== null) {
    params.set("assignee", query.assignee);
  }
  if (query.milestone !== null) {
    params.set("milestone", query.milestone);
  }
  if (entity === "issue" && query.type !== null) {
    params.set("type", query.type);
  }
  if (entity === "pull" && query.review !== null) {
    params.set("review", query.review);
  }
  const defaults = defaultListQuery(entity);
  if (query.sort !== defaults.sort) {
    params.set("sort", query.sort);
  }
  if (query.order !== defaults.order) {
    params.set("order", query.order);
  }
  if (typeof options.limit === "number") {
    params.set("limit", String(options.limit));
  }
  if (options.after !== undefined && options.after !== null && String(options.after).length > 0) {
    params.set("after", String(options.after));
  }
  return params;
}

/**
 * Format the canonical browser URL for `/issues` or `/pulls`, omitting defaults.
 *
 * @param {ListEntity} entity
 * @param {ListQueryState} query
 * @returns {string}
 */
export function formatListPageHref(entity, query) {
  const basePath = entity === "issue" ? "/issues" : "/pulls";
  const defaults = defaultListQuery(entity);
  const params = new URLSearchParams();
  if (query.state !== defaults.state) {
    params.set("state", query.state);
  }
  if (query.substate !== null) {
    params.set("substate", query.substate);
  }
  if (query.q.trim().length > 0) {
    params.set("q", query.q.trim());
  }
  if (query.author !== null) {
    params.set("author", query.author);
  }
  for (const label of query.labels) {
    params.append("label", label);
  }
  if (query.assignee !== null) {
    params.set("assignee", query.assignee);
  }
  if (query.milestone !== null) {
    params.set("milestone", query.milestone);
  }
  if (entity === "issue" && query.type !== null) {
    params.set("type", query.type);
  }
  if (entity === "pull" && query.review !== null) {
    params.set("review", query.review);
  }
  if (query.sort !== defaults.sort) {
    params.set("sort", query.sort);
  }
  if (query.order !== defaults.order) {
    params.set("order", query.order);
  }
  if (query.density !== defaults.density) {
    params.set("density", query.density);
  }
  const qs = params.toString();
  return qs.length > 0 ? `${basePath}?${qs}` : basePath;
}

/**
 * Split a row's labels into at most *maxVisible* chips plus an overflow count and tooltip.
 *
 * @template {{name: string}} T
 * @param {readonly T[]} labels
 * @param {number} [maxVisible]
 * @returns {{visible: T[], overflowCount: number, overflowTip: string | null}}
 */
export function partitionRowLabels(labels, maxVisible = MAX_VISIBLE_ROW_LABELS) {
  if (labels.length <= maxVisible) {
    return { visible: [...labels], overflowCount: 0, overflowTip: null };
  }
  const visible = labels.slice(0, maxVisible);
  const rest = labels.slice(maxVisible);
  return {
    visible,
    overflowCount: rest.length,
    overflowTip: rest.map((l) => l.name).join(", "),
  };
}

/**
 * Describe a truthful empty-state message for `/issues` or `/pulls`. *whole* is false for a
 * saved list that lacks some of what GitHub counts, among which a filter's matches may be.
 *
 * @param {ListEntity} entity
 * @param {{
 *   state: ListStateFilter,
 *   hasIssuesEnabled?: boolean,
 *   hasFilters?: boolean,
 *   whole?: boolean,
 *   reason?: string | null,
 * }} info
 * @returns {{text: string, canClearFilters: boolean}}
 */
export function describeListEmptyState(entity, info) {
  const plural = entity === "issue" ? "issues" : "pull requests";
  if (info.reason === "not_github") {
    return { text: "This server serves no GitHub repository.", canClearFilters: false };
  }
  if (entity === "issue" && info.hasIssuesEnabled === false) {
    return { text: "Issues are disabled for this repository.", canClearFilters: false };
  }
  if (info.reason === "not_cached") {
    return {
      text: `No ${plural} saved yet. Refresh to fetch from GitHub.`,
      canClearFilters: false,
    };
  }
  if (info.hasFilters) {
    const fetched = info.whole === false ? " fetched so far" : "";
    return { text: `No ${plural}${fetched} match the current filters.`, canClearFilters: true };
  }
  if (info.state === "open") {
    return { text: `No open ${plural}.`, canClearFilters: false };
  }
  if (info.state === "closed") {
    return { text: `No closed ${plural}.`, canClearFilters: false };
  }
  return { text: `No ${plural} in this repository.`, canClearFilters: false };
}

/**
 * Build persistent Open / Closed / All `.tab-btn` buttons with tabular counts so live
 * updates never recreate buttons or drop keyboard focus.
 *
 * @param {Document} doc
 * @param {(filter: ListStateFilter) => void} onSelect
 * @param {MetabrowserPublicSdk} mb
 * @param {string} [dataAttr]
 */
export function createListStateTabs(doc, onSelect, mb, dataAttr = "data-list-filter") {
  /** @type {Map<string, {button: HTMLButtonElement, count: HTMLSpanElement}>} */
  const buttons = new Map();
  const nodes = STATE_TABS.map((tab) => {
    const button = doc.createElement("button");
    button.type = "button";
    button.className = "tab-btn";
    button.setAttribute("role", "tab");
    button.setAttribute(dataAttr, tab.id);
    button.setAttribute("aria-selected", "false");
    const label = doc.createElement("span");
    label.textContent = tab.label;
    const count = doc.createElement("span");
    count.className = "github-pulls-filter-count";
    count.hidden = true;
    button.append(label, count);
    button.addEventListener("click", () => onSelect(tab.id));
    buttons.set(tab.id, { button, count });
    return button;
  });

  /**
   * @param {string} activeFilter
   * @param {Record<string, number> | null | undefined} totals
   */
  function sync(activeFilter, totals) {
    for (const tab of STATE_TABS) {
      const entry = buttons.get(tab.id);
      if (!entry) {
        continue;
      }
      const active = tab.id === activeFilter;
      entry.button.classList.toggle("active", active);
      entry.button.setAttribute("aria-selected", active ? "true" : "false");
      const num = totals && typeof totals[tab.id] === "number" ? totals[tab.id] : null;
      if (num !== null) {
        entry.count.hidden = false;
        entry.count.textContent = ` ${mb.formatInteger(num)}`;
      } else {
        entry.count.hidden = true;
        entry.count.textContent = "";
      }
    }
  }

  return { nodes, sync };
}

/**
 * Render an overlapping stack of up to 3 assignee avatars (+N overflow) into *host*.
 *
 * @param {HTMLElement} host
 * @param {readonly {name?: string | null, login?: string | null, avatar_url?: string | null}[]} assignees
 * @param {Document} doc
 */
export function renderAssigneeStack(host, assignees, doc) {
  if (!Array.isArray(assignees) || assignees.length === 0) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  host.hidden = false;
  const names = assignees.map((a) => a.login || a.name || "user");
  host.setAttribute("aria-label", `Assigned to ${names.join(", ")}`);
  host.setAttribute("data-tip-text", `Assigned to ${names.join(", ")}`);
  /** @type {HTMLElement[]} */
  const nodes = [];
  const visible = assignees.slice(0, MAX_VISIBLE_ASSIGNEES);
  for (const person of visible) {
    const label = person.login || person.name || "user";
    const src = avatarUrl(person.avatar_url);
    const wrap = doc.createElement("span");
    wrap.className = "github-assignee-avatar";
    if (src) {
      const img = doc.createElement("img");
      img.src = src;
      img.alt = "";
      img.width = 18;
      img.height = 18;
      img.loading = "lazy";
      wrap.append(img);
    } else {
      wrap.textContent = label.slice(0, 1).toUpperCase();
    }
    nodes.push(wrap);
  }
  const extra = assignees.length - visible.length;
  if (extra > 0) {
    const more = doc.createElement("span");
    more.className = "github-assignee-overflow";
    more.textContent = `+${extra}`;
    nodes.push(more);
  }
  host.replaceChildren(...nodes);
}

/**
 * Render a muted tabular comment count badge with Lucide `message-square` glyph when `count > 0`.
 *
 * @param {HTMLElement} host
 * @param {number} count
 * @param {Document} doc
 * @param {MetabrowserPublicSdk | null} mb
 */
export function renderCommentCount(host, count, doc, mb) {
  if (typeof count !== "number" || count <= 0) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  host.hidden = false;
  const formatted = mb ? mb.formatInteger(count) : String(count);
  host.setAttribute("aria-label", `${formatted} ${count === 1 ? "comment" : "comments"}`);
  host.setAttribute("data-tip-text", `${formatted} ${count === 1 ? "comment" : "comments"}`);
  /** @type {Node[]} */
  const children = [];
  const glyph = cloneGlyph(doc, "messageSquare");
  if (glyph !== null) {
    const icon = doc.createElement("span");
    icon.className = "github-inline-meta-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.append(glyph);
    children.push(icon);
  }
  const num = doc.createElement("span");
  num.className = "github-comment-count-num";
  num.textContent = formatted;
  children.push(num);
  host.replaceChildren(...children);
}

/**
 * Render a muted milestone indicator pill when *title* is present.
 *
 * @param {HTMLElement} host
 * @param {string | null} title
 * @param {Document} doc
 */
export function renderMilestonePill(host, title, doc) {
  if (!title) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  host.hidden = false;
  host.setAttribute("data-tip-text", `Milestone: ${title}`);
  /** @type {Node[]} */
  const children = [];
  const glyph = cloneGlyph(doc, "milestone");
  if (glyph !== null) {
    const icon = doc.createElement("span");
    icon.className = "github-inline-meta-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.append(glyph);
    children.push(icon);
  }
  const text = doc.createElement("span");
  text.textContent = title;
  children.push(text);
  host.replaceChildren(...children);
}

/**
 * Render a muted sub-issues completion cue (`2/5`) when `total > 0`.
 *
 * @param {HTMLElement} host
 * @param {{total: number, completed: number, percent_completed?: number} | null} subIssues
 * @param {Document} doc
 */
export function renderSubIssuesCue(host, subIssues, doc) {
  if (!subIssues || typeof subIssues.total !== "number" || subIssues.total <= 0) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  host.hidden = false;
  const label = `${subIssues.completed} of ${subIssues.total} sub-issues completed`;
  host.setAttribute("aria-label", label);
  host.setAttribute("data-tip-text", label);
  /** @type {Node[]} */
  const children = [];
  const glyph = cloneGlyph(doc, "listTodo");
  if (glyph !== null) {
    const icon = doc.createElement("span");
    icon.className = "github-inline-meta-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.append(glyph);
    children.push(icon);
  }
  const text = doc.createElement("span");
  text.textContent = `${subIssues.completed}/${subIssues.total}`;
  children.push(text);
  host.replaceChildren(...children);
}

/**
 * Mount the shared faceted filter, search, sort, and density toolbar for `/issues` or `/pulls`.
 *
 * @param {HTMLElement} host
 * @param {{
 *   entity: ListEntity,
 *   query: ListQueryState,
 *   facets?: ListFacets | null,
 *   mb: MetabrowserPublicSdk,
 *   onChange: (next: ListQueryState) => void,
 * }} options
 */
export function mountListToolbar(host, options) {
  const { entity, mb, onChange } = options;
  const doc = host.ownerDocument;
  const fc =
    mb.filterControls &&
    typeof mb.filterControls.menuGroupHtml === "function" &&
    typeof mb.filterControls.groupHtml === "function" &&
    typeof mb.filterControls.bind === "function"
      ? mb.filterControls
      : null;
  let current = { ...options.query, labels: [...options.query.labels] };
  /** @type {ListFacets} */
  let facets = options.facets ?? {};
  let facetsSignature = JSON.stringify(facets);
  /** @type {ReturnType<typeof setTimeout> | null} */
  let searchTimer = null;
  /** @type {string | null} */
  let openMenu = null;
  /** @type {(() => void) | null} */
  let unbindMenus = null;
  let disposed = false;

  const bar = doc.createElement("div");
  bar.className = "github-list-toolbar";
  bar.setAttribute("role", "search");
  bar.setAttribute("aria-label", entity === "issue" ? "Filter issues" : "Filter pull requests");

  // Search box (persistent input element so typing never loses focus across toolbar syncs).
  const searchWrap = doc.createElement("div");
  searchWrap.className = "github-list-search-wrap";
  const searchInput = doc.createElement("input");
  searchInput.type = "search";
  searchInput.className = "github-list-search-input";
  searchInput.placeholder =
    entity === "issue"
      ? "Search issues by title, #number, or label…"
      : "Search pull requests by title, #number, or branch…";
  searchInput.setAttribute(
    "aria-label",
    entity === "issue" ? "Search issues" : "Search pull requests",
  );
  searchInput.value = current.q;
  const searchClear = doc.createElement("button");
  searchClear.type = "button";
  searchClear.className = "icon-btn github-list-search-clear";
  searchClear.setAttribute("aria-label", "Clear search");
  const clearSvg = cloneGlyph(doc, "LIST_CLEAR_GLYPH");
  if (clearSvg) {
    searchClear.replaceChildren(clearSvg);
  }
  searchClear.hidden = current.q.length === 0;
  searchWrap.append(searchInput, searchClear);

  const filtersWrap = doc.createElement("div");
  filtersWrap.className = "github-list-filters";

  bar.append(searchWrap, filtersWrap);
  host.replaceChildren(bar);

  /** @param {Partial<ListQueryState>} patch */
  function emit(patch) {
    if (disposed) {
      return;
    }
    const next = {
      ...current,
      ...patch,
      labels: patch.labels !== undefined ? [...patch.labels] : [...current.labels],
    };
    current = next;
    renderFilters();
    onChange(next);
  }

  function flushSearch() {
    if (searchTimer !== null) {
      clearTimeout(searchTimer);
      searchTimer = null;
    }
    const nextQ = searchInput.value.trim();
    searchClear.hidden = searchInput.value.length === 0;
    if (nextQ !== current.q) {
      emit({ q: nextQ });
    }
  }

  searchInput.addEventListener("input", () => {
    searchClear.hidden = searchInput.value.length === 0;
    if (searchTimer !== null) {
      clearTimeout(searchTimer);
    }
    searchTimer = setTimeout(flushSearch, SEARCH_DEBOUNCE_MS);
  });
  searchInput.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      flushSearch();
    } else if (event.key === "Escape") {
      if (searchInput.value.length > 0) {
        event.preventDefault();
        searchInput.value = "";
        flushSearch();
      } else {
        searchInput.blur();
      }
    }
  });
  searchClear.addEventListener("click", () => {
    searchInput.value = "";
    flushSearch();
    searchInput.focus();
  });

  function buildSubstateHtml() {
    if (!fc) {
      return "";
    }
    if (entity === "issue" && current.state === "closed") {
      return fc.groupHtml({
        key: "substate",
        label: "Closed reason",
        select: "one",
        layout: "joined",
        value: current.substate ?? "all",
        options: [
          { value: "all", label: "All closed" },
          { value: "completed", label: "Completed" },
          { value: "not_planned", label: "Not planned" },
        ],
      });
    }
    if (entity === "pull" && current.state === "open") {
      return fc.groupHtml({
        key: "substate",
        label: "Pull request status",
        select: "one",
        layout: "joined",
        value: current.substate ?? "all",
        options: [
          { value: "all", label: "All open" },
          { value: "ready", label: "Ready" },
          { value: "draft", label: "Draft" },
        ],
      });
    }
    if (entity === "pull" && current.state === "closed") {
      return fc.groupHtml({
        key: "substate",
        label: "Closed outcome",
        select: "one",
        layout: "joined",
        value: current.substate ?? "all",
        options: [
          { value: "all", label: "All closed" },
          { value: "merged", label: "Merged" },
          { value: "unmerged", label: "Closed unmerged" },
        ],
      });
    }
    return "";
  }

  function renderFilters() {
    if (!fc) {
      return;
    }
    const restoreFocus = typeof fc.keepFocus === "function" ? fc.keepFocus(filtersWrap) : null;
    unbindMenus?.();
    unbindMenus = null;

    const idPrefix = `github-${entity}-filter`;
    const authorOptions = (facets.authors ?? []).map((login) => ({
      value: login,
      label: login,
    }));
    if (current.author && !authorOptions.some((o) => o.value === current.author)) {
      authorOptions.unshift({ value: current.author, label: current.author });
    }

    const labelOptions = (facets.labels ?? []).map((lbl) => ({
      value: lbl.name,
      label: lbl.name,
      tip: lbl.description ?? undefined,
    }));
    for (const activeLabel of current.labels) {
      if (!labelOptions.some((o) => o.value.toLowerCase() === activeLabel.toLowerCase())) {
        labelOptions.unshift({ value: activeLabel, label: activeLabel, tip: undefined });
      }
    }

    const assigneeOptions = [
      { value: "none", label: "Unassigned" },
      ...(facets.assignees ?? []).map((login) => ({ value: login, label: login })),
    ];
    if (
      current.assignee &&
      current.assignee !== "none" &&
      !assigneeOptions.some((o) => o.value === current.assignee)
    ) {
      assigneeOptions.push({ value: current.assignee, label: current.assignee });
    }

    const milestoneOptions = [
      { value: "none", label: "No milestone" },
      ...(facets.milestones ?? []).map((title) => ({ value: title, label: title })),
    ];
    if (
      current.milestone &&
      current.milestone !== "none" &&
      !milestoneOptions.some((o) => o.value === current.milestone)
    ) {
      milestoneOptions.push({ value: current.milestone, label: current.milestone });
    }

    const parts = [buildSubstateHtml()];

    parts.push(
      fc.menuGroupHtml({
        key: "author",
        label: "Author",
        select: "one",
        anyLabel: "Author",
        anyValue: "",
        value: current.author ?? "",
        open: openMenu === "author",
        menuId: `${idPrefix}-author`,
        options: authorOptions,
      }),
    );

    parts.push(
      fc.menuGroupHtml({
        key: "label",
        label: "Labels",
        select: "many",
        anyLabel: "Labels",
        value: current.labels,
        open: openMenu === "label",
        menuId: `${idPrefix}-labels`,
        options: labelOptions,
      }),
    );

    parts.push(
      fc.menuGroupHtml({
        key: "assignee",
        label: "Assignees",
        select: "one",
        anyLabel: "Assignees",
        anyValue: "",
        value: current.assignee ?? "",
        open: openMenu === "assignee",
        menuId: `${idPrefix}-assignees`,
        options: assigneeOptions,
      }),
    );

    if (milestoneOptions.length > 1 || current.milestone !== null) {
      parts.push(
        fc.menuGroupHtml({
          key: "milestone",
          label: "Milestones",
          select: "one",
          anyLabel: "Milestones",
          anyValue: "",
          value: current.milestone ?? "",
          open: openMenu === "milestone",
          menuId: `${idPrefix}-milestones`,
          options: milestoneOptions,
        }),
      );
    }

    if (entity === "issue") {
      const typeOptions = (facets.types ?? []).map((t) => ({
        value: t.name,
        label: t.name,
        tip: t.description ?? undefined,
      }));
      if (current.type && !typeOptions.some((o) => o.value === current.type)) {
        typeOptions.unshift({ value: current.type, label: current.type, tip: undefined });
      }
      if (typeOptions.length > 0) {
        parts.push(
          fc.menuGroupHtml({
            key: "type",
            label: "Type",
            select: "one",
            anyLabel: "Type",
            anyValue: "",
            value: current.type ?? "",
            open: openMenu === "type",
            menuId: `${idPrefix}-type`,
            options: typeOptions,
          }),
        );
      }
    } else {
      parts.push(
        fc.menuGroupHtml({
          key: "review",
          label: "Reviews",
          select: "one",
          anyLabel: "Reviews",
          anyValue: "",
          value: current.review ?? "",
          open: openMenu === "review",
          menuId: `${idPrefix}-review`,
          options: [...REVIEW_OPTIONS],
        }),
      );
    }

    const sortKey = `${current.sort}:${current.order}`;
    parts.push(
      fc.menuGroupHtml({
        key: "sort",
        label: "Sort",
        select: "one",
        anyLabel: "Sort",
        value: sortKey,
        open: openMenu === "sort",
        menuId: `${idPrefix}-sort`,
        options: [...SORT_OPTIONS],
      }),
    );

    parts.push(
      fc.groupHtml({
        key: "density",
        label: "Row density",
        select: "one",
        layout: "joined",
        className: "github-list-density-group",
        value: current.density,
        options: [
          { value: "comfortable", label: "Comfortable" },
          { value: "compact", label: "Compact" },
        ],
      }),
    );

    if (hasCustomServerQuery(entity, current)) {
      parts.push(fc.clearHtml({ label: "Clear filters" }));
    }

    filtersWrap.innerHTML = parts.filter(Boolean).join("");
    unbindMenus = fc.bind(filtersWrap, {
      onChange(key, value) {
        if (key === "substate") {
          emit({ substate: value === "all" || value === "" ? null : value });
        } else if (key === "density") {
          if (value === "comfortable" || value === "compact") {
            emit({ density: value });
          }
        }
      },
      onMenuToggle(key, open) {
        openMenu = open ? key : openMenu === key ? null : openMenu;
        renderFilters();
      },
      onMenuPick(key, value) {
        if (key === "label") {
          if (value === null || value === "") {
            openMenu = null;
            emit({ labels: [] });
          } else {
            const exists = current.labels.some((l) => l.toLowerCase() === value.toLowerCase());
            const nextLabels = exists
              ? current.labels.filter((l) => l.toLowerCase() !== value.toLowerCase())
              : [...current.labels, value].slice(0, 8);
            emit({ labels: nextLabels });
          }
          return;
        }
        openMenu = null;
        if (key === "author") {
          emit({ author: value && value.length > 0 ? value : null });
        } else if (key === "assignee") {
          emit({ assignee: value && value.length > 0 ? value : null });
        } else if (key === "milestone") {
          emit({ milestone: value && value.length > 0 ? value : null });
        } else if (key === "type") {
          emit({ type: value && value.length > 0 ? value : null });
        } else if (key === "review") {
          emit({ review: value && VALID_REVIEWS.has(value) ? value : null });
        } else if (key === "sort" && typeof value === "string" && value.includes(":")) {
          const [s, o] = value.split(":", 2);
          if (VALID_SORTS.has(s) && VALID_ORDERS.has(o)) {
            emit({
              sort: /** @type {ListSortField} */ (s),
              order: /** @type {ListSortOrder} */ (o),
            });
          }
        }
      },
      onClear() {
        openMenu = null;
        const defaults = defaultListQuery(entity);
        searchInput.value = "";
        searchClear.hidden = true;
        emit({
          ...defaults,
          state: current.state,
          density: current.density,
        });
      },
    });
    restoreFocus?.();
  }

  renderFilters();

  return Object.freeze({
    /**
     * @param {ListQueryState} nextQuery
     * @param {ListFacets | null | undefined} [nextFacets]
     */
    sync(nextQuery, nextFacets) {
      if (disposed) {
        return;
      }
      const next = { ...nextQuery, labels: [...nextQuery.labels] };
      const queryChanged = JSON.stringify(next) !== JSON.stringify(current);
      let facetsChanged = false;
      if (nextFacets !== undefined) {
        const normalizedFacets = nextFacets ?? {};
        if (normalizedFacets !== facets) {
          const nextSig = JSON.stringify(normalizedFacets);
          if (nextSig !== facetsSignature) {
            facetsSignature = nextSig;
            facetsChanged = true;
          }
          facets = normalizedFacets;
        }
      }
      current = next;
      if (doc.activeElement !== searchInput && searchInput.value !== current.q) {
        searchInput.value = current.q;
        searchClear.hidden = current.q.length === 0;
      }
      if (queryChanged || facetsChanged) {
        renderFilters();
      }
    },
    dispose() {
      disposed = true;
      if (searchTimer !== null) {
        clearTimeout(searchTimer);
        searchTimer = null;
      }
      unbindMenus?.();
      unbindMenus = null;
      bar.remove();
    },
  });
}
