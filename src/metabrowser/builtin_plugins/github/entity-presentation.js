// Canonical Issue and Pull Request presentation model shared across all GitHub densities:
// compact navigation rows (`issues-panel.js`, `pulls-panel.js`), `/issues` and `/pulls`
// overview wide rows (`issues-page.js`, `pulls-page.js`), `/issue/<N>` and `/pull/<N>`
// detail headers and sticky scroll bars (`issue-page.js`, `pull-page.js`), and activity rows.
//
// Owns:
// - `GitHubEntityDescriptor` (`describeGitHubEntity`): one normalized shape for Issue and PR
//   catalog rows and full records.
// - `pullCommentBreakdown` & `pullCommentsCount`: faithful GitHub discussion comment counts
//   matching GraphQL `totalCommentsCount` (`IssueComment` + `ReviewComment` + non-empty
//   `Review` bodies, never raw `len(reviews)`).
// - `formatCommentBreakdown`: plain-English count label with constituent GitHub object
//   breakdown when multiple comment kinds contribute.
// - `renderCommentTally` / `createCommentTallyElement` / `createDetailCommentAnchor`: one
//   Lucide `message-square` + tabular-numeral primitive honoring the per-density zero/label
//   policy (`detail` always shows `[💬 N comments]`; `nav`/`overview`/`sticky`/`event` show
//   compact `[💬 N]` only when `N > 0`).

import { avatarUrl, isPlainClick, labelColorProperties } from "./github-ui.js";
import { displayIssueState, ISSUE_STATES } from "./issue-state.js";
import { displayState, PULL_STATES } from "./pull-state.js";

/**
 * @typedef {"issue" | "pull"} GitHubEntityKind
 * @typedef {"nav" | "overview" | "detail" | "sticky" | "event"} EntityDensity
 *
 * @typedef {{
 *   total: number,
 *   conversation: number,
 *   inlineReview: number,
 *   reviewSummaries: number,
 * }} CommentBreakdown
 *
 * @typedef {{
 *   name: string,
 *   login: string | null,
 *   avatarUrl: string | null,
 *   isBot: boolean,
 *   contributorId: string | null,
 * }} GitHubEntityAuthor
 *
 * @typedef {{
 *   kind: GitHubEntityKind,
 *   number: number,
 *   href: string,
 *   title: string,
 *   displayState: import("./issue-state.js").IssueDisplayState | import("./pull-state.js").PullState,
 *   stateLabel: string,
 *   author: GitHubEntityAuthor,
 *   createdAt: string | null,
 *   updatedAt: string | null,
 *   closedAt: string | null,
 *   closedVerb: "closed" | "merged" | null,
 *   commentsCount: number,
 *   commentBreakdown: CommentBreakdown | null,
 *   reactionsCount: number,
 *   labels: import("./github-ui.js").PullLabel[],
 *   assignees: Array<{name?: string | null, login?: string | null, avatar_url?: string | null}>,
 *   milestone: string | null,
 *   subIssues: {total: number, completed: number, percent_completed: number} | null,
 *   issueType: {name: string, color: string | null, description: string | null} | null,
 *   headRef: string | null,
 *   baseRef: string | null,
 *   headLabel: string | null,
 *   baseLabel: string | null,
 *   headSha: string | null,
 *   reviewDecision: "APPROVED" | "CHANGES_REQUESTED" | "REVIEW_REQUIRED" | null,
 *   stack: unknown,
 * }} GitHubEntityDescriptor
 *
 * @typedef {{
 *   doc?: Document,
 *   mb?: MetabrowserPublicSdk | null,
 *   density?: EntityDensity,
 *   showZero?: boolean,
 *   verbose?: boolean,
 *   breakdown?: CommentBreakdown | null,
 *   ariaHidden?: boolean,
 *   tooltip?: boolean,
 * }} CommentTallyOptions
 */

/** @type {Readonly<Record<EntityDensity, Readonly<{showZero: boolean, verbose: boolean}>>>} */
export const DENSITY_COMMENT_POLICY = Object.freeze({
  nav: Object.freeze({ showZero: false, verbose: false }),
  overview: Object.freeze({ showZero: false, verbose: false }),
  detail: Object.freeze({ showZero: true, verbose: true }),
  sticky: Object.freeze({ showZero: false, verbose: false }),
  event: Object.freeze({ showZero: false, verbose: false }),
});

/** @type {Readonly<{messageSquare: string}>} */
const GLYPHS = Object.freeze({
  // Lucide `message-square` scaled optically inside a 30x30 viewBox (20% smaller box than
  // edge-to-edge 24x24, with stroke-width 2.5 preserving the exact 1.17px visual stroke at
  // `--icon-glyph` 14px so it does not loom over adjacent numerals).
  messageSquare: // Lucide `message-square`
    '<svg viewBox="-3 -2.5 30 30" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/></svg>',
});

export const MESSAGE_SQUARE_GLYPH = GLYPHS.messageSquare;

const SAFE_ISSUE_HREF_RE = /^\/issue\/[1-9][0-9]{0,9}(?:$|[?#])/;
const SAFE_PULL_HREF_RE = /^\/pull\/[1-9][0-9]{0,9}(?:$|\/|[?#])/;
const ISSUE_TYPE_COLOR_RE = /^[a-z][a-z0-9_-]{0,31}$/i;

/** @type {WeakMap<object, Element | null>} */
const parsedGlyphByParser = new WeakMap();

/**
 * Clone the canonical Lucide `message-square` SVG glyph into *doc*.
 * Returns null only in minimal DOM shims without `DOMParser` or `doc.importNode`.
 *
 * @param {Document} doc
 * @returns {Node | null}
 */
export function cloneMessageSquareGlyph(doc) {
  if (typeof DOMParser === "undefined" || typeof doc.importNode !== "function") {
    return null;
  }
  let shape = parsedGlyphByParser.get(DOMParser);
  if (shape === undefined) {
    shape = new DOMParser().parseFromString(MESSAGE_SQUARE_GLYPH, "text/html").body
      .firstElementChild;
    parsedGlyphByParser.set(DOMParser, shape);
  }
  return shape === null ? null : doc.importNode(shape, true);
}

/** @param {unknown} value */
function nonEmptyString(value) {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** @param {unknown} value */
function nonNegativeInt(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    return null;
  }
  return Math.trunc(value);
}

/**
 * Normalize an untrusted comment count field from catalog or API payloads to a non-negative
 * integer (defaulting to `0`).
 *
 * @param {unknown} value
 * @returns {number}
 */
export function normalizeCommentCount(value) {
  return nonNegativeInt(value) ?? 0;
}

/** @param {number} count @param {MetabrowserPublicSdk | null | undefined} mb */
function formatCount(count, mb) {
  return mb && typeof mb.formatInteger === "function" ? mb.formatInteger(count) : String(count);
}

/**
 * Compute the constituent GitHub discussion comment breakdown for a loaded `PullRecord`
 * (`issue_comments`, `review_comments`, and non-empty `reviews` bodies).
 *
 * Returns `null` when *record* does not carry pull-record comment arrays (for example,
 * during core preview or when inspecting a catalog summary row).
 *
 * @param {Record<string, any> | null | undefined} record
 * @returns {CommentBreakdown | null}
 */
export function pullCommentBreakdown(record) {
  if (record === null || record === undefined || typeof record !== "object") {
    return null;
  }
  const hasIssueComments = Array.isArray(record.issue_comments);
  const hasReviewComments = Array.isArray(record.review_comments);
  const hasReviews = Array.isArray(record.reviews);
  if (!hasIssueComments && !hasReviewComments && !hasReviews) {
    return null;
  }
  const conversation = hasIssueComments ? record.issue_comments.length : 0;
  const inlineReview = hasReviewComments ? record.review_comments.length : 0;
  let reviewSummaries = 0;
  if (hasReviews) {
    for (const review of record.reviews) {
      if (review && typeof review.body === "string" && review.body.trim().length > 0) {
        reviewSummaries += 1;
      }
    }
  }
  return {
    total: conversation + inlineReview + reviewSummaries,
    conversation,
    inlineReview,
    reviewSummaries,
  };
}

/**
 * Total discussion comments for a Pull Request from a loaded `PullRecord` or catalog fallback:
 *   `issue_comments.length + review_comments.length + nonEmptyReviewBodies`
 *
 * Loaded PR records include non-empty formal review summary bodies even when GitHub's
 * catalog `totalCommentsCount` omits them; empty-body wrapper `Review` records (such as bare
 * approvals or inline-comment wrappers) are never counted. Falls back to catalog *listed*
 * `comments_count` during core preview, and takes `Math.max(breakdown.total, listed)` when
 * any comment list on the record was truncated at the server bound.
 *
 * @param {Record<string, any> | null | undefined} record
 * @param {number | {commentsCount?: number | null, comments_count?: number | null} | null} [listed]
 * @returns {number}
 */
export function pullCommentsCount(record, listed = null) {
  const listedVal =
    typeof listed === "number"
      ? nonNegativeInt(listed)
      : listed !== null && typeof listed === "object"
        ? nonNegativeInt(listed.commentsCount ?? listed.comments_count)
        : null;
  const breakdown = pullCommentBreakdown(record);
  if (breakdown !== null) {
    const truncated =
      record !== null &&
      record !== undefined &&
      typeof record === "object" &&
      record.truncated &&
      typeof record.truncated === "object" &&
      (record.truncated.issue_comments === true ||
        record.truncated.review_comments === true ||
        record.truncated.reviews === true);
    if (truncated && listedVal !== null) {
      return Math.max(breakdown.total, listedVal);
    }
    return breakdown.total;
  }
  if (listedVal !== null) {
    return listedVal;
  }
  if (record !== null && record !== undefined && typeof record === "object") {
    const direct = nonNegativeInt(record.comments_count ?? record.pull?.comments_count);
    if (direct !== null) {
      return direct;
    }
  }
  return 0;
}

/**
 * Format a plain-English comment count string (`"0 comments"`, `"1 comment"`, `"5 comments"`),
 * appending the constituent GitHub object breakdown whenever multiple kinds contribute
 * (for example, `"5 comments (2 conversation, 2 inline review, 1 review summary)"`).
 *
 * @param {CommentBreakdown | number} input
 * @param {MetabrowserPublicSdk | null} [mb]
 * @returns {string}
 */
export function formatCommentBreakdown(input, mb = null) {
  if (typeof input === "number") {
    const count = nonNegativeInt(input) ?? 0;
    return `${formatCount(count, mb)} ${count === 1 ? "comment" : "comments"}`;
  }
  const conversation = nonNegativeInt(input.conversation) ?? 0;
  const inlineReview = nonNegativeInt(input.inlineReview) ?? 0;
  const reviewSummaries = nonNegativeInt(input.reviewSummaries) ?? 0;
  const total = nonNegativeInt(input.total) ?? conversation + inlineReview + reviewSummaries;
  const base = `${formatCount(total, mb)} ${total === 1 ? "comment" : "comments"}`;
  if (total === 0) {
    return base;
  }
  /** @type {string[]} */
  const parts = [];
  if (conversation > 0) {
    parts.push(`${formatCount(conversation, mb)} conversation`);
  }
  if (inlineReview > 0) {
    parts.push(`${formatCount(inlineReview, mb)} inline review`);
  }
  if (reviewSummaries > 0) {
    parts.push(
      `${formatCount(reviewSummaries, mb)} ${reviewSummaries === 1 ? "review summary" : "review summaries"}`,
    );
  }
  return parts.length > 1 ? `${base} (${parts.join(", ")})` : base;
}

/**
 * Normalize an Issue or Pull Request catalog row or full record into one canonical
 * `GitHubEntityDescriptor`. Pure.
 *
 * @param {GitHubEntityKind} kind
 * @param {Record<string, any>} raw
 * @param {{
 *   repoName?: string | null,
 *   knownLabels?: ReadonlyMap<string, {name: string, color?: string | null, description?: string | null}> | null,
 *   listed?: number | {commentsCount?: number | null, comments_count?: number | null} | null,
 * }} [ctx]
 * @returns {GitHubEntityDescriptor}
 */
export function describeGitHubEntity(kind, raw, ctx = {}) {
  const isPull = kind === "pull";
  const source =
    isPull && raw.pull && typeof raw.pull === "object"
      ? raw.pull
      : !isPull && raw.issue && typeof raw.issue === "object"
        ? raw.issue
        : raw;

  const number = nonNegativeInt(source.number) ?? 0;
  const rawActor = source.actor && typeof source.actor === "object" ? source.actor : null;
  const login = nonEmptyString(rawActor?.login) ?? nonEmptyString(source.author);
  const authorName = nonEmptyString(rawActor?.name) ?? login ?? "ghost";
  const authorAvatar = avatarUrl(rawActor?.avatar_url ?? source.author_avatar_url);
  const authorIsBot = rawActor?.is_bot === true || source.author_is_bot === true;
  const contributorId = nonEmptyString(rawActor?.contributor_id);

  const labelMap = ctx.knownLabels ?? null;
  const rawLabels = Array.isArray(source.labels) ? source.labels : [];
  /** @type {import("./github-ui.js").PullLabel[]} */
  const labels = rawLabels.flatMap((/** @type {any} */ entry) => {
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

  const rawMilestone = source.milestone;
  const milestone =
    typeof rawMilestone === "string"
      ? nonEmptyString(rawMilestone)
      : rawMilestone && typeof rawMilestone === "object"
        ? nonEmptyString(rawMilestone.title)
        : null;

  const assignees = Array.isArray(source.assignees) ? source.assignees : [];
  const createdAt = nonEmptyString(source.created_at);
  const updatedAt = nonEmptyString(source.updated_at);
  const reactionsCount = nonNegativeInt(source.reactions_count) ?? 0;

  if (isPull) {
    const pullState = displayState(source);
    const repoName = ctx.repoName ?? null;
    const baseRef = nonEmptyString(source.base?.ref);
    const headRef = nonEmptyString(source.head?.ref);
    const headRepo = nonEmptyString(source.head?.repository);
    const headLabel =
      headRef === null
        ? null
        : headRepo !== null &&
            repoName !== null &&
            headRepo.toLowerCase() !== repoName.toLowerCase()
          ? `${headRepo}:${headRef}`
          : headRef;
    const headSha = nonEmptyString(source.head?.sha);
    const rawReview = nonEmptyString(source.review_decision)?.toUpperCase() ?? null;
    const reviewDecision =
      rawReview === "APPROVED" ||
      rawReview === "CHANGES_REQUESTED" ||
      rawReview === "REVIEW_REQUIRED"
        ? reviewDecisionCast(rawReview)
        : null;
    const commentBreakdown = pullCommentBreakdown(raw);
    const commentsCount = pullCommentsCount(raw, ctx.listed ?? source.comments_count ?? null);
    const closedAt =
      pullState === "merged"
        ? (nonEmptyString(source.merged_at) ?? nonEmptyString(source.closed_at))
        : pullState === "closed"
          ? nonEmptyString(source.closed_at)
          : null;
    const closedVerb = pullState === "merged" ? "merged" : pullState === "closed" ? "closed" : null;
    const rawPullHref = source.href;
    const pullHref =
      typeof rawPullHref === "string" && SAFE_PULL_HREF_RE.test(rawPullHref)
        ? rawPullHref
        : `/pull/${number}`;
    return {
      kind: "pull",
      number,
      href: pullHref,
      title: typeof source.title === "string" ? source.title : "",
      displayState: pullState,
      stateLabel: PULL_STATES[pullState].label,
      author: {
        name: authorName,
        login,
        avatarUrl: authorAvatar,
        isBot: authorIsBot,
        contributorId,
      },
      createdAt,
      updatedAt,
      closedAt,
      closedVerb,
      commentsCount,
      commentBreakdown,
      reactionsCount,
      labels,
      assignees,
      milestone,
      subIssues: null,
      issueType: null,
      headRef,
      baseRef,
      headLabel,
      baseLabel: baseRef,
      headSha,
      reviewDecision,
      stack: source.stack ?? null,
    };
  }

  const issueState = displayIssueState(source);
  const rawType =
    source.issue_type && typeof source.issue_type === "object" ? source.issue_type : null;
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

  const rawSub =
    source.sub_issues && typeof source.sub_issues === "object" ? source.sub_issues : null;
  const subTotal = rawSub ? nonNegativeInt(rawSub.total) : null;
  const subIssues =
    subTotal !== null && subTotal > 0
      ? {
          total: subTotal,
          completed: nonNegativeInt(rawSub?.completed) ?? 0,
          percent_completed: nonNegativeInt(rawSub?.percent_completed) ?? 0,
        }
      : null;

  const commentsCount =
    nonNegativeInt(source.comments_count) ??
    (Array.isArray(raw.comments) ? raw.comments.length : 0);
  const rawHref = source.href;
  const href =
    typeof rawHref === "string" && SAFE_ISSUE_HREF_RE.test(rawHref) ? rawHref : `/issue/${number}`;

  return {
    kind: "issue",
    number,
    href,
    title: typeof source.title === "string" ? source.title : "",
    displayState: issueState,
    stateLabel: ISSUE_STATES[issueState].label,
    author: {
      name: authorName,
      login,
      avatarUrl: authorAvatar,
      isBot: authorIsBot,
      contributorId,
    },
    createdAt,
    updatedAt,
    closedAt: issueState !== "open" ? nonEmptyString(source.closed_at) : null,
    closedVerb: issueState !== "open" ? "closed" : null,
    commentsCount,
    commentBreakdown: null,
    reactionsCount,
    labels,
    assignees,
    milestone,
    subIssues,
    issueType,
    headRef: null,
    baseRef: null,
    headLabel: null,
    baseLabel: null,
    headSha: null,
    reviewDecision: null,
    stack: null,
  };
}

/**
 * @param {"APPROVED" | "CHANGES_REQUESTED" | "REVIEW_REQUIRED"} value
 * @returns {"APPROVED" | "CHANGES_REQUESTED" | "REVIEW_REQUIRED"}
 */
function reviewDecisionCast(value) {
  return value;
}

/** @param {HTMLElement} element @param {string} name */
function removeAttr(element, name) {
  if (typeof element.removeAttribute === "function") {
    element.removeAttribute(name);
  }
}

/**
 * Render the canonical comment tally (`[💬 N]` or `[💬 N comments]`) into *host* using
 * Lucide `message-square` and tabular numerals, honoring per-density zero/label rules.
 *
 * Returns `true` when the tally is visible and `false` when hidden.
 *
 * @param {HTMLElement} host
 * @param {number} count
 * @param {CommentTallyOptions} [options]
 * @returns {boolean}
 */
export function renderCommentTally(host, count, options = {}) {
  const density = options.density ?? "overview";
  const policy = DENSITY_COMMENT_POLICY[density] ?? DENSITY_COMMENT_POLICY.overview;
  const showZero = options.showZero ?? policy.showZero;
  const verbose = options.verbose ?? policy.verbose;
  const safeCount = nonNegativeInt(count);

  if (safeCount === null || (safeCount === 0 && !showZero)) {
    host.hidden = true;
    removeAttr(host, "aria-label");
    removeAttr(host, "data-tip-text");
    host.replaceChildren();
    return false;
  }

  const doc = options.doc ?? host.ownerDocument ?? document;
  const mb = options.mb ?? null;
  const formatted = formatCount(safeCount, mb);
  const word = safeCount === 1 ? "comment" : "comments";
  const visibleText = verbose ? `${formatted} ${word}` : formatted;
  const detailedLabel =
    options.breakdown != null
      ? formatCommentBreakdown({ ...options.breakdown, total: safeCount }, mb)
      : formatCommentBreakdown(safeCount, mb);

  host.hidden = false;
  if (host.classList && typeof host.classList.add === "function") {
    host.classList.add("github-comment-count");
  }
  if (options.ariaHidden === true) {
    host.setAttribute("aria-hidden", "true");
    removeAttr(host, "aria-label");
  } else {
    removeAttr(host, "aria-hidden");
    host.setAttribute("aria-label", detailedLabel);
  }
  if (options.tooltip !== false && (!verbose || detailedLabel !== visibleText)) {
    host.setAttribute("data-tip-text", detailedLabel);
  } else {
    removeAttr(host, "data-tip-text");
  }

  /** @type {Node[]} */
  const children = [];
  const glyph = cloneMessageSquareGlyph(doc);
  if (glyph !== null) {
    const icon = doc.createElement("span");
    icon.className = "github-inline-meta-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.append(glyph);
    children.push(icon);
  }
  const num = doc.createElement("span");
  num.className = "github-comment-count-num";
  if (verbose) {
    const figure = doc.createElement("span");
    figure.className = "summary-number";
    figure.textContent = formatted;
    num.append(figure, ` ${word}`);
  } else {
    num.textContent = formatted;
  }
  children.push(num);
  host.replaceChildren(...children);
  return true;
}

/**
 * Create a standalone `<span class="github-comment-count">` element for *density* (for
 * example, `"sticky"` or `"event"`). Returns `null` when the density policy hides zero.
 *
 * @param {number} count
 * @param {CommentTallyOptions} [options]
 * @returns {HTMLElement | null}
 */
export function createCommentTallyElement(count, options = {}) {
  const doc = options.doc ?? document;
  const host = doc.createElement("span");
  host.className = "github-comment-count";
  const shown = renderCommentTally(host, count, { ...options, doc });
  return shown ? host : null;
}

/**
 * Create the interactive `[💬 N comments]` conversation anchor used in Tier 2
 * (`.github-pull-meta`) on both `/issue/<N>` and `/pull/<N>` detail page headers
 * (`density: "detail"`, always visible including `[💬 0 comments]`).
 *
 * @param {number} count
 * @param {{
 *   doc?: Document,
 *   mb?: MetabrowserPublicSdk | null,
 *   href: string,
 *   breakdown?: CommentBreakdown | null,
 *   onActivate: () => void,
 *   signal?: AbortSignal,
 * }} options
 * @returns {HTMLAnchorElement}
 */
export function createDetailCommentAnchor(count, options) {
  const doc = options.doc ?? document;
  const link = doc.createElement("a");
  link.className = "github-comment-count github-comment-count-link";
  link.setAttribute("href", options.href);
  renderCommentTally(link, count, {
    doc,
    mb: options.mb ?? null,
    density: "detail",
    breakdown: options.breakdown ?? null,
  });
  link.addEventListener(
    "click",
    (event) => {
      if (options.signal?.aborted || !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      options.onActivate();
    },
    options.signal ? { signal: options.signal } : undefined,
  );
  return link;
}

/**
 * Scroll *target* smoothly into view while respecting `prefers-reduced-motion: reduce`.
 *
 * @param {Element | null | undefined} target
 */
export function scrollToConversationTarget(target) {
  if (!target || typeof target.scrollIntoView !== "function") {
    return;
  }
  const reduced =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
}
