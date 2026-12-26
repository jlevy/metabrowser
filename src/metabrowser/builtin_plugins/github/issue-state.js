// An issue's display state, one vocabulary for the Issues tab's rows, the `/issues` list,
// and the `/issue/<n>` page header: the three states GitHub distinguishes, each with its
// distinct Lucide v1.17.0 shape, an OKLCH token in GitHub's hue, and an accessible label.
// Color is never the only signal, since all three shapes differ and the label is always present.

/** @typedef {"open" | "completed" | "not_planned"} IssueDisplayState */

/** @type {Readonly<Record<IssueDisplayState, {icon: string, label: string}>>} */
export const ISSUE_STATES = Object.freeze({
  open: Object.freeze({ icon: "circleDot", label: "Open" }),
  completed: Object.freeze({ icon: "circleCheck", label: "Closed as completed" }),
  not_planned: Object.freeze({ icon: "circleSlash", label: "Closed as not planned" }),
});

// Lucide v1.17.0 (ISC; https://lucide.dev) glyphs, matching docs/design-system-icons.md.
const STROKE =
  'viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
  'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';
/** @type {Readonly<Record<string, string>>} */
const GLYPHS = Object.freeze({
  circleDot: // Lucide `circle-dot`
  `<svg ${STROKE}><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="1"/></svg>`,
  circleCheck: // Lucide `circle-check`
  `<svg ${STROKE}><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>`,
  circleSlash: // Lucide `circle-slash`
  `<svg ${STROKE}><circle cx="12" cy="12" r="10"/><line x1="9" x2="15" y1="15" y2="9"/></svg>`,
});

/**
 * Derive the canonical 3-way GitHub issue display state, matching Python
 * `derive_issue_display_state` (`objects/common.py`).
 *
 * @param {Record<string, any>} issue
 * @returns {IssueDisplayState}
 */
export function displayIssueState(issue) {
  const rawState = typeof issue.state === "string" ? issue.state.toLowerCase() : "";
  if (rawState === "open") {
    return "open";
  }
  const rawReason =
    typeof issue.state_reason === "string"
      ? issue.state_reason.toLowerCase()
      : typeof issue.stateReason === "string"
        ? issue.stateReason.toLowerCase()
        : "";
  if (rawReason === "not_planned" || rawReason === "duplicate") {
    return "not_planned";
  }
  if (rawState === "not_planned") {
    return "not_planned";
  }
  if (rawState === "completed") {
    return "completed";
  }
  return "completed";
}

/** @type {Map<string, Map<number, {state: IssueDisplayState, updatedAt: string, title: string | null}>>} */
const listedIssues = new Map();
const LISTED_SOURCES = 4;

/** @param {string} source */
function heldFor(source) {
  let held = listedIssues.get(source);
  if (held === undefined) {
    held = new Map();
    listedIssues.set(source, held);
    for (const oldest of listedIssues.keys()) {
      if (listedIssues.size <= LISTED_SOURCES) {
        break;
      }
      listedIssues.delete(oldest);
    }
  }
  return held;
}

/**
 * @param {string} list
 * @param {IssueDisplayState} state
 */
function listHolds(list, state) {
  if (list === "open") {
    return state === "open";
  }
  return list === "all" || (list === "closed" && state !== "open");
}

/**
 * Record listed issue states for *source*, replacing older entries and clearing rows dropped
 * from the active filter window.
 *
 * @param {string} source
 * @param {string} list
 * @param {{number: number, state: IssueDisplayState, updatedAt: string | null, title?: string}[]} rows
 * @param {{append?: boolean}} [options]
 */
export function noteListedIssues(source, list, rows, { append = false } = {}) {
  const held = heldFor(source);
  const holds = new Set();
  for (const row of rows) {
    holds.add(row.number);
    const entry = held.get(row.number);
    if (row.updatedAt === null || (entry !== undefined && entry.updatedAt > row.updatedAt)) {
      continue;
    }
    held.set(row.number, {
      state: row.state,
      updatedAt: row.updatedAt,
      title: typeof row.title === "string" && row.title !== "" ? row.title : null,
    });
  }
  if (append) {
    return;
  }
  for (const [number, entry] of held) {
    if (!holds.has(number) && listHolds(list, entry.state)) {
      held.delete(number);
    }
  }
}

/**
 * @param {string | null} source
 * @param {number} number
 */
export function listedIssueState(source, number) {
  return source === null ? null : (listedIssues.get(source)?.get(number) ?? null);
}

/** @param {number} number */
export function listedIssueAnywhere(number) {
  /** @type {{state: IssueDisplayState, updatedAt: string, title: string | null} | null} */
  let found = null;
  for (const held of listedIssues.values()) {
    const row = held.get(number);
    if (row === undefined) {
      continue;
    }
    if (found !== null) {
      return null;
    }
    found = row;
  }
  return found;
}

/** @type {Map<string, Element | null>} */
const glyphs = new Map();

/** @param {IssueDisplayState} state */
function glyph(state) {
  let shape = glyphs.get(state);
  if (shape === undefined) {
    const markup = GLYPHS[ISSUE_STATES[state].icon] ?? "";
    shape = new DOMParser().parseFromString(markup, "text/html").body.firstElementChild;
    glyphs.set(state, shape);
  }
  return shape === null ? null : document.importNode(shape, true);
}

/**
 * Build an issue state icon element (`.github-issue-state-icon[data-state]`).
 *
 * @param {IssueDisplayState} state
 * @param {{named?: boolean}} [options]
 */
export function issueStateIcon(state, options = {}) {
  const icon = document.createElement("span");
  icon.className = "github-issue-state-icon";
  icon.dataset.state = state;
  if (options.named === false) {
    icon.setAttribute("aria-hidden", "true");
  } else {
    icon.setAttribute("role", "img");
    icon.setAttribute("aria-label", ISSUE_STATES[state].label);
  }
  const shape = glyph(state);
  if (shape !== null) {
    icon.append(shape);
  }
  return icon;
}
