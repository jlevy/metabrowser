// Shared GitHub Conversation & Timeline view engine for Pull Requests and Issues.
//
// Parameterized over `{ kind: "pull" | "issue", markdownRoute, ... }` so Pull Request
// and Issue pages share one rendered-Markdown LRU cache, one inert KPress + Mermaid
// pipeline, one permalink anchor/scroll controller, one comment card builder (with
// role/bot badges, edited cue, reactions bar, and minimized disclosure), one unified
// 2 px vertical timeline rail for all GitHub lifecycle & cross-reference events, and
// PR review-thread grouping with resolved/unresolved toggles and suggestion diff previews.
//
// Loaded on demand inside `builtin_plugins/github/` (zero eager startup bytes).

import {
  authorAssociationBadge,
  authorLabel,
  botBadge,
  commitRef,
  describeLabel,
  editedCue,
  entityMention,
  h,
  isPlainClick,
  issueMentionState,
  labelChip,
  minimizedDisclosure,
  outside,
  pullAge,
  reactionsBar,
  safeLink,
  stateBadge,
} from "./github-ui.js";

// Bounded rendered-Markdown caches shared across PR and Issue pages. Measured in
// pull-page.js (2026-11-12) so revisiting pages stays instant within ~6 MB worst-case.
export const RENDERED_DESCRIPTIONS = 64;
export const RENDERED_DESCRIPTION_CHARS = 1_000_000;
export const RENDERED_PARTS = 256;
export const RENDERED_PART_CHARS = 2_000_000;
export const TIMELINE_HELD_MAX_S = 3600;

/**
 * Estimate a retained JSON response without serializing another copy of a large
 * discussion. Count strings as UTF-16, like file payloads in view-composition.js.
 * Include nested review threads, hunks and metadata even when their tab is hidden.
 * @param {unknown} value
 * @returns {number}
 */
function retainedResponseBytes(value) {
  if (typeof value === "string") {
    return value.length * 2;
  }
  if (value === null || typeof value !== "object") {
    return typeof value === "number" ? 8 : 0;
  }
  let bytes = 0;
  if (Array.isArray(value)) {
    for (const item of value) {
      bytes += retainedResponseBytes(item);
    }
  } else {
    for (const [key, item] of Object.entries(value)) {
      bytes += key.length * 2 + retainedResponseBytes(item);
    }
  }
  return bytes;
}

/**
 * Updating a suspended surface can evict it. Let the controller finish accepting
 * this response before any disposal can run.
 * @param {((bytes: number) => void) | undefined} report
 * @param {unknown} response
 */
export function reportResponseBytes(report, response) {
  if (report) {
    const bytes = retainedResponseBytes(response);
    queueMicrotask(() => report(bytes));
  }
}

/**
 * @typedef {"pull" | "issue"} ConversationKind
 * @typedef {{
 *   kind: string,
 *   id?: string,
 *   oid?: string,
 *   subject?: string,
 *   committed_at?: string | null,
 *   author?: string | null,
 *   author_avatar_url?: string | null,
 *   status_state?: string | null,
 *   actor?: string | null,
 *   actor_avatar_url?: string | null,
 *   created_at?: string | null,
 *   label?: {name: string, color?: string | null, description?: string | null},
 *   assignee?: string | null,
 *   assignee_avatar_url?: string | null,
 *   milestone_title?: string | null,
 *   previous_title?: string | null,
 *   current_title?: string | null,
 *   ref_name?: string | null,
 *   previous_ref_name?: string | null,
 *   current_ref_name?: string | null,
 *   before_oid?: string | null,
 *   after_oid?: string | null,
 *   requested_reviewer?: string | null,
 *   requested_reviewer_avatar_url?: string | null,
 *   requested_team?: string | null,
 *   dismissal_message?: string | null,
 *   source_kind?: "pull" | "issue",
 *   source_number?: number,
 *   source_title?: string,
 *   source_state?: string,
 *   source_state_reason?: string | null,
 *   source_repository?: string | null,
 *   source_url?: string | null,
 *   will_close_target?: boolean,
 *   commit_oid?: string | null,
 *   commit_message?: string | null,
 *   commit_url?: string | null,
 *   commit_repository?: string | null,
 *   issue_type_name?: string | null,
 *   prev_issue_type_name?: string | null,
 *   subject_number?: number | null,
 *   subject_title?: string | null,
 *   subject_state?: string | null,
 *   subject_state_reason?: string | null,
 *   subject_url?: string | null,
 *   state_reason?: string | null,
 *   lock_reason?: string | null,
 *   merge_ref_name?: string | null,
 *   closer_number?: number | null,
 *   closer_title?: string | null,
 *   closer_url?: string | null,
 *   closer_repository?: string | null,
 * }} UnifiedTimelineEvent
 *
 * @typedef {{
 *   state: "complete" | "partial" | "unavailable",
 *   events: UnifiedTimelineEvent[],
 *   reviewThreads: ReviewThreadInfo[],
 *   closingIssues: ClosingIssueInfo[],
 *   commentMeta: Record<string, CommentEnrichmentInfo>,
 *   descriptionEditedAt: string | null,
 *   descriptionReactions: import("./github-ui.js").ReactionSummary[],
 *   refreshing: boolean,
 *   retryable: boolean,
 *   heldMs: number | null,
 * }} UnifiedTimelineProjection
 *
 * @typedef {{
 *   id?: string,
 *   root_comment_id: string | number,
 *   is_resolved: boolean,
 *   is_outdated?: boolean,
 *   resolved_by?: string | null,
 *   resolved_by_avatar_url?: string | null,
 * }} ReviewThreadInfo
 *
 * @typedef {{
 *   number: number,
 *   title: string,
 *   state: string,
 *   state_reason?: string | null,
 *   repository?: string | null,
 *   href?: string | null,
 * }} ClosingIssueInfo
 *
 * @typedef {{
 *   last_edited_at?: string | null,
 *   is_minimized?: boolean,
 *   minimized_reason?: string | null,
 * }} CommentEnrichmentInfo
 */

/** @typedef {{text: string, html: string, size: number}} RenderedEntry */

/**
 * Create a bounded two-pool rendered-Markdown LRU cache (descriptions vs other parts),
 * keyed by `(source, kind, number, part, text)` with FNV-1a spread and exact text equality.
 */
export function createRenderedTextCache() {
  /** @type {Map<string, RenderedEntry>} */
  const descriptions = new Map();
  /** @type {Map<string, RenderedEntry>} */
  const parts = new Map();
  let descriptionChars = 0;
  let partChars = 0;
  /** @type {unknown} */
  let keptAssets = null;

  /**
   * @param {string} source
   * @param {ConversationKind} kind
   * @param {number} number
   * @param {string} part
   * @param {string} value
   */
  function makeKey(source, kind, number, part, value) {
    let hash = 0x811c9dc5;
    for (let index = 0; index < value.length; index += 1) {
      hash = Math.imul(hash ^ value.charCodeAt(index), 0x01000193);
    }
    const prefix = kind === "pull" ? `${source}\n${number}` : `${source}\n${kind}\n${number}`;
    return `${prefix}\n${part}\n${value.length}:${(hash >>> 0).toString(16)}`;
  }

  /**
   * @param {string | null} source
   * @param {ConversationKind} kind
   * @param {number} number
   * @param {string} part
   * @param {string} value
   * @param {Record<string, any>} rendered
   */
  function remember(source, kind, number, part, value, rendered) {
    if (source === null || typeof rendered.html !== "string") {
      return;
    }
    if (rendered.assets !== undefined) {
      keptAssets = rendered.assets;
    }
    const key = makeKey(source, kind, number, part, value);
    const bodyOnly = part === "body";
    const pool = bodyOnly ? descriptions : parts;
    const maxEntries = bodyOnly ? RENDERED_DESCRIPTIONS : RENDERED_PARTS;
    const maxChars = bodyOnly ? RENDERED_DESCRIPTION_CHARS : RENDERED_PART_CHARS;
    const previous = pool.get(key);
    if (previous !== undefined) {
      pool.delete(key);
      if (bodyOnly) {
        descriptionChars -= previous.size;
      } else {
        partChars -= previous.size;
      }
    }
    const size = value.length + rendered.html.length;
    if (size > maxChars) {
      return;
    }
    pool.set(key, { text: value, html: rendered.html, size });
    if (bodyOnly) {
      descriptionChars += size;
    } else {
      partChars += size;
    }
    for (const [oldest, entry] of pool) {
      if (pool.size <= maxEntries && (bodyOnly ? descriptionChars : partChars) <= maxChars) {
        break;
      }
      pool.delete(oldest);
      if (bodyOnly) {
        descriptionChars -= entry.size;
      } else {
        partChars -= entry.size;
      }
    }
  }

  /**
   * @param {string | null} source
   * @param {ConversationKind} kind
   * @param {number} number
   * @param {string} part
   * @param {string} value
   * @returns {Record<string, any> | null}
   */
  function lookup(source, kind, number, part, value) {
    if (source === null) {
      return null;
    }
    const key = makeKey(source, kind, number, part, value);
    const pool = part === "body" ? descriptions : parts;
    const found = pool.get(key);
    if (found === undefined || found.text !== value) {
      return null;
    }
    pool.delete(key);
    pool.set(key, found);
    return { html: found.html, assets: keptAssets };
  }

  function stats() {
    return {
      descriptions: { texts: descriptions.size, chars: descriptionChars },
      parts: { texts: parts.size, chars: partChars },
    };
  }

  function clear() {
    descriptions.clear();
    parts.clear();
    descriptionChars = 0;
    partChars = 0;
    keptAssets = null;
  }

  return Object.freeze({ remember, lookup, stats, clear });
}

/** Shared singleton rendered-Markdown cache used across PR and Issue pages in one document. */
export const sharedRenderedTextCache = createRenderedTextCache();

/**
 * Whether *value* is a positive GitHub numeric database ID (wire string or safe integer).
 *
 * @param {unknown} value
 * @returns {boolean}
 */
function isNumericDatabaseId(value) {
  return (
    (typeof value === "string" && /^[1-9][0-9]{0,19}$/.test(value)) ||
    (typeof value === "number" && Number.isSafeInteger(value) && value >= 1)
  );
}

/**
 * Whether *value* is a positive safe integer issue or pull request number.
 *
 * @param {unknown} value
 * @returns {value is number}
 */
function isPositiveEntityNumber(value) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 1;
}

/**
 * Parse a `GET /api/plugin/github/pull-timeline`, `POST /api/plugin/github/pull-timeline-refresh`,
 * or `POST /api/plugin/github/issue-timeline` answer into a typed projection preserving all
 * expanded GitHub timeline events, review threads, closing issues, and comment edit/minimized
 * metadata.
 *
 * @param {unknown} value
 * @param {string} revision
 * @returns {UnifiedTimelineProjection | null}
 */
export function parseUnifiedTimelineProjection(value, revision) {
  if (value === null || typeof value !== "object") {
    return null;
  }
  const answer = /** @type {Record<string, unknown>} */ (value);
  const state = answer.state;
  if (
    answer.record_revision !== revision ||
    (state !== "complete" && state !== "partial" && state !== "unavailable") ||
    !Array.isArray(answer.events)
  ) {
    return null;
  }
  /** @type {UnifiedTimelineEvent[]} */
  const events = [];
  for (const raw of answer.events) {
    if (!raw || typeof raw !== "object" || typeof raw.kind !== "string") {
      continue;
    }
    const ev = /** @type {UnifiedTimelineEvent} */ (raw);
    if (ev.kind === "commit") {
      if (typeof ev.oid === "string" && /^[a-f0-9]{40}$/.test(ev.oid)) {
        events.push(ev);
      }
    } else if (ev.kind === "comment" || ev.kind === "review") {
      if (typeof ev.id === "string" && /^[1-9][0-9]{0,19}$/.test(ev.id)) {
        events.push(ev);
      }
    } else if (
      ev.kind === "cross_referenced" ||
      ev.kind === "connected" ||
      ev.kind === "disconnected"
    ) {
      if (
        isPositiveEntityNumber(ev.source_number) &&
        (ev.source_url === undefined ||
          ev.source_url === null ||
          safeLink(ev.source_url, "") !== null)
      ) {
        events.push(ev);
      }
    } else if (
      ev.kind === "sub_issue_added" ||
      ev.kind === "sub_issue_removed" ||
      ev.kind === "parent_issue_added" ||
      ev.kind === "parent_issue_removed"
    ) {
      if (
        isPositiveEntityNumber(ev.subject_number) &&
        (ev.subject_url === undefined ||
          ev.subject_url === null ||
          safeLink(ev.subject_url, "") !== null)
      ) {
        events.push(ev);
      }
    } else if (ev.kind === "referenced") {
      if (
        typeof ev.commit_oid === "string" &&
        /^[a-f0-9]{40}$/.test(ev.commit_oid) &&
        (ev.commit_url === undefined ||
          ev.commit_url === null ||
          safeLink(ev.commit_url, "") !== null)
      ) {
        events.push(ev);
      }
    } else if (ev.kind === "closed") {
      if (
        ev.closer_url === undefined ||
        ev.closer_url === null ||
        safeLink(ev.closer_url, "") !== null
      ) {
        events.push(ev);
      }
    } else {
      events.push(ev);
    }
  }
  /** @type {ReviewThreadInfo[]} */
  const reviewThreads = [];
  if (Array.isArray(answer.review_threads)) {
    for (const raw of answer.review_threads) {
      if (
        raw &&
        typeof raw === "object" &&
        isNumericDatabaseId(raw.root_comment_id) &&
        typeof raw.is_resolved === "boolean"
      ) {
        const rootId = String(raw.root_comment_id);
        reviewThreads.push({
          id: typeof raw.id === "string" && raw.id ? raw.id : `thread:${rootId}`,
          root_comment_id: rootId,
          is_resolved: raw.is_resolved,
          is_outdated: raw.is_outdated === true,
          resolved_by: typeof raw.resolved_by === "string" ? raw.resolved_by : null,
          resolved_by_avatar_url:
            typeof raw.resolved_by_avatar_url === "string" ? raw.resolved_by_avatar_url : null,
        });
      }
    }
  }
  /** @type {ClosingIssueInfo[]} */
  const closingIssues = Array.isArray(answer.closing_issues)
    ? answer.closing_issues.filter(
        (item) => item && typeof item === "object" && isPositiveEntityNumber(item.number),
      )
    : [];
  /** @type {Record<string, CommentEnrichmentInfo>} */
  const commentMeta =
    answer.comment_meta && typeof answer.comment_meta === "object"
      ? /** @type {Record<string, CommentEnrichmentInfo>} */ (answer.comment_meta)
      : {};
  const descriptionEditedAt =
    typeof answer.description_edited_at === "string" && answer.description_edited_at
      ? answer.description_edited_at
      : null;
  /** @type {import("./github-ui.js").ReactionSummary[]} */
  const descriptionReactions = [];
  if (Array.isArray(answer.description_reactions)) {
    for (const raw of answer.description_reactions) {
      if (
        raw &&
        typeof raw === "object" &&
        typeof raw.content === "string" &&
        raw.content &&
        typeof raw.count === "number" &&
        Number.isInteger(raw.count) &&
        raw.count > 0
      ) {
        descriptionReactions.push({ content: raw.content, count: raw.count });
      }
    }
  }
  const refreshing = answer.refreshing === true;
  const retryable = state !== "complete" && answer.retryable === true;
  const hold =
    answer.hold !== null && typeof answer.hold === "object"
      ? /** @type {Record<string, unknown>} */ (answer.hold)
      : null;
  const wait = answer.retry_after_s ?? hold?.retry_after_s ?? null;
  const heldMs =
    retryable &&
    typeof wait === "number" &&
    Number.isInteger(wait) &&
    wait >= 1 &&
    wait <= TIMELINE_HELD_MAX_S
      ? wait * 1000
      : null;
  return {
    state,
    events,
    reviewThreads,
    closingIssues,
    commentMeta,
    descriptionEditedAt,
    descriptionReactions,
    refreshing,
    retryable,
    heldMs,
  };
}

/**
 * Render one GitHub Conversation card (description, issue comment, or PR review) with
 * avatar-preserving actor identity, role/author/bot badges, clickable permalink anchor
 * (`#issuecomment-<id>` or `#pullrequestreview-<id>`), edited cue, reactions bar, and
 * minimized-comment disclosure.
 *
 * @param {{
 *   kind: "description" | "comment" | "review",
 *   anchorId?: string | null,
 *   author: string,
 *   avatar: string | null,
 *   association?: string | null,
 *   isBot?: boolean,
 *   isOriginalAuthor?: boolean,
 *   verb: string,
 *   at: string | null,
 *   editedAt?: string | null,
 *   reviewBadge?: {state: string, label: string} | null,
 *   reactions?: ReadonlyArray<import("./github-ui.js").ReactionSummary>,
 *   isMinimized?: boolean,
 *   minimizedReason?: string | null,
 *   bodyNode: HTMLElement | null,
 *   afterNodes?: HTMLElement[],
 *   onAnchorClick?: (anchorId: string) => void,
 *   mb: MetabrowserPublicSdk,
 * }} options
 * @returns {HTMLElement}
 */
export function buildConversationCard(options) {
  const { mb } = options;
  /** @type {Array<Node | string | null>} */
  const headChildren = [authorLabel(mb, options.author, options.avatar)];
  const bot = botBadge(options.isBot);
  if (bot) {
    headChildren.push(" ", bot);
  }
  const role = authorAssociationBadge(options.association);
  if (role) {
    headChildren.push(" ", role);
  }
  if (options.isOriginalAuthor && options.kind !== "description") {
    const opBadge = authorAssociationBadge("author");
    if (opBadge) {
      headChildren.push(" ", opBadge);
    }
  }
  headChildren.push(` ${options.verb} `);
  if (options.at === null) {
    headChildren.push("(pending)");
  } else if (options.anchorId) {
    const anchorId = options.anchorId;
    const link = h(
      "a",
      {
        href: `#${anchorId}`,
        class: "github-comment-permalink",
        "data-tip-text": "Link to comment",
      },
      [pullAge(mb, options.at)],
    );
    link.addEventListener("click", (event) => {
      if (isPlainClick(event)) {
        event.preventDefault();
        if (options.onAnchorClick) {
          options.onAnchorClick(anchorId);
        } else if (typeof window.history?.replaceState === "function") {
          window.history.replaceState(window.history.state, "", `#${anchorId}`);
          link.closest(".github-pull-card")?.scrollIntoView?.({ block: "nearest" });
        }
      }
    });
    headChildren.push(link);
  } else {
    headChildren.push(pullAge(mb, options.at));
  }
  const edited = editedCue(options.editedAt, mb);
  if (edited) {
    headChildren.push(" · ", edited);
  }
  if (options.reviewBadge) {
    headChildren.push(
      " ",
      stateBadge(options.reviewBadge.state, options.reviewBadge.label, "review"),
    );
  }
  const head = h("div", { class: "github-pull-card-head" }, headChildren);
  const innerNodes = [
    ...(options.bodyNode ? [options.bodyNode] : []),
    ...(options.reactions && options.reactions.length > 0
      ? [reactionsBar(options.reactions, mb)].filter((n) => n !== null)
      : []),
    ...(options.afterNodes ?? []),
  ];
  const cardAttrs = {
    class: `page-card github-pull-card github-pull-${options.kind} github-pull-event`,
    ...(options.anchorId ? { id: options.anchorId } : {}),
  };
  if (options.isMinimized) {
    const hiddenWrap = h("div", { class: "github-minimized-card-content" }, innerNodes);
    return h("section", cardAttrs, [
      head,
      minimizedDisclosure(options.minimizedReason, hiddenWrap),
    ]);
  }
  return h("section", cardAttrs, [head, ...innerNodes]);
}

/**
 * Format a compact branch/tag ref chip using `mb.refChip` when available.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} name
 * @returns {HTMLElement}
 */
function timelineRefChip(mb, name) {
  if (typeof mb.refChip === "function") {
    return mb.refChip(name, { label: name, kind: "remote", menu: false });
  }
  return h("span", { class: "git-ref git-ref-remote" }, [name]);
}

/**
 * Extract `owner/repo` from a GitHub issue/PR URL when it points to another repository.
 *
 * @param {string | null | undefined} url
 * @param {string | null | undefined} sameRepo
 * @returns {string | null}
 */
function crossRepoFromUrl(url, sameRepo) {
  if (typeof url !== "string" || !url) {
    return null;
  }
  const safe = safeLink(url, "");
  if (safe === null) {
    return null;
  }
  try {
    const parsed = new URL(safe);
    const segments = parsed.pathname.split("/").filter(Boolean);
    if (segments.length >= 2) {
      const repo = `${segments[0]}/${segments[1]}`;
      if (!sameRepo || repo.toLowerCase() !== sameRepo.toLowerCase()) {
        return repo;
      }
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Build an `entityMention` node for `cross_referenced`, `connected`, or `disconnected`
 * events sharing `TimelineCrossRefEvent`'s `source_*` wire fields.
 *
 * @param {UnifiedTimelineEvent} event
 * @param {{
 *   mb: MetabrowserPublicSdk,
 *   onOpenRoute?: (href: string) => void,
 *   sameRepo?: string | null,
 * }} deps
 * @returns {HTMLElement | null}
 */
function renderSourceEntityMention(event, deps) {
  const sourceKind = event.source_kind === "pull" ? "pull" : "issue";
  const sourceNum = isPositiveEntityNumber(event.source_number) ? event.source_number : 0;
  if (sourceNum <= 0) {
    return null;
  }
  const sameRepo =
    !event.source_repository ||
    (typeof deps.sameRepo === "string" &&
      event.source_repository.toLowerCase() === deps.sameRepo.toLowerCase());
  const href = sameRepo
    ? sourceKind === "pull"
      ? `/pull/${sourceNum}`
      : `/issue/${sourceNum}`
    : (event.source_url ?? null);
  const external = !sameRepo;
  const state =
    sourceKind === "issue"
      ? issueMentionState(event.source_state, event.source_state_reason)
      : (event.source_state ?? "open");
  return entityMention({
    kind: sourceKind,
    state,
    state_reason: sourceKind === "issue" ? (event.source_state_reason ?? null) : null,
    title: event.source_title ?? "",
    number: sourceNum,
    href,
    external,
    repository: sameRepo ? null : (event.source_repository ?? null),
    onOpen: deps.onOpenRoute,
    mb: deps.mb,
  });
}

/**
 * Render one non-card timeline event row on the shared 2 px vertical timeline rail
 * (`labeled`, `assigned`, `milestoned`, `renamed`, `closed`, `reopened`, `merged`,
 * `head_ref_force_pushed`, `head_ref_deleted`, `base_ref_changed`, `review_requested`,
 * `cross_referenced`, `referenced`, `connected`, `locked`, `pinned`, `issue_type_*`,
 * `sub_issue_*`, `parent_issue_*`). Returns null for card/commit items handled elsewhere.
 *
 * @param {UnifiedTimelineEvent} event
 * @param {{
 *   mb: MetabrowserPublicSdk,
 *   knownLabels?: ReadonlyMap<string, import("./github-ui.js").RepositoryLabel>,
 *   onOpenRoute?: (href: string) => void,
 *   sameRepo?: string | null,
 * }} deps
 * @returns {HTMLElement | null}
 */
export function renderTimelineEventRow(event, deps) {
  const { mb } = deps;
  const kind = event.kind;
  if (kind === "comment" || kind === "review" || kind === "commit") {
    return null;
  }
  const actor = event.actor ? authorLabel(mb, event.actor, event.actor_avatar_url ?? null) : null;
  const when =
    typeof event.created_at === "string" && Number.isFinite(Date.parse(event.created_at))
      ? pullAge(mb, event.created_at)
      : null;
  /** @type {Array<Node | string | null>} */
  const content = [];
  if (actor) {
    content.push(actor, " ");
  }

  switch (kind) {
    case "labeled":
    case "unlabeled": {
      const lbl = event.label
        ? labelChip(describeLabel(event.label, deps.knownLabels))
        : h("span", { class: "github-pull-label" }, ["label"]);
      content.push(kind === "labeled" ? "added " : "removed ", lbl);
      break;
    }
    case "assigned":
    case "unassigned": {
      const target = event.assignee
        ? authorLabel(mb, event.assignee, event.assignee_avatar_url ?? null)
        : "someone";
      content.push(kind === "assigned" ? "assigned " : "unassigned ", target);
      break;
    }
    case "milestoned":
    case "demilestoned": {
      const title = event.milestone_title ?? "milestone";
      content.push(
        kind === "milestoned" ? "added this to milestone " : "removed this from milestone ",
        h("span", { class: "github-milestone-pill" }, [title]),
      );
      break;
    }
    case "renamed": {
      content.push(
        "changed the title ",
        h("del", { class: "github-rename-old" }, [event.previous_title ?? ""]),
        " ",
        h("span", { class: "github-rename-arrow", "aria-hidden": "true" }, ["→"]),
        " ",
        h("ins", { class: "github-rename-new" }, [event.current_title ?? ""]),
      );
      break;
    }
    case "closed": {
      const reason =
        event.state_reason === "not_planned"
          ? " as not planned"
          : event.state_reason === "duplicate"
            ? " as duplicate"
            : event.state_reason === "completed"
              ? " as completed"
              : "";
      content.push(`closed this${reason}`);
      if (typeof event.commit_oid === "string" && /^[a-f0-9]{40}$/.test(event.commit_oid)) {
        content.push(" in ", commitRef({ oid: event.commit_oid, mb }));
      } else if (isPositiveEntityNumber(event.closer_number)) {
        const sameRepo =
          !event.closer_repository ||
          (typeof deps.sameRepo === "string" &&
            event.closer_repository.toLowerCase() === deps.sameRepo.toLowerCase());
        content.push(
          " in ",
          entityMention({
            kind: "pull",
            state: "merged",
            title: event.closer_title ?? "",
            number: event.closer_number,
            href: sameRepo ? `/pull/${event.closer_number}` : (event.closer_url ?? null),
            external: !sameRepo,
            repository: sameRepo ? null : (event.closer_repository ?? null),
            onOpen: deps.onOpenRoute,
            mb,
          }),
        );
      }
      break;
    }
    case "reopened":
      content.push("reopened this");
      break;
    case "merged":
      content.push("merged");
      if (typeof event.commit_oid === "string" && /^[a-f0-9]{40}$/.test(event.commit_oid)) {
        content.push(" commit ", commitRef({ oid: event.commit_oid, mb }));
      }
      if (event.merge_ref_name) {
        content.push(" into ", timelineRefChip(mb, event.merge_ref_name));
      }
      break;
    case "convert_to_draft":
      content.push("marked this pull request as draft");
      break;
    case "ready_for_review":
      content.push("marked this pull request as ready for review");
      break;
    case "locked":
      content.push(
        event.lock_reason
          ? `locked as ${event.lock_reason} and limited conversation to collaborators`
          : "locked and limited conversation to collaborators",
      );
      break;
    case "unlocked":
      content.push("unlocked this conversation");
      break;
    case "pinned":
      content.push("pinned this issue");
      break;
    case "unpinned":
      content.push("unpinned this issue");
      break;
    case "auto_merge_enabled":
      content.push("enabled auto-merge");
      break;
    case "auto_merge_disabled":
      content.push("disabled auto-merge");
      break;
    case "head_ref_force_pushed":
      content.push("force-pushed");
      if (event.ref_name) {
        content.push(" ", timelineRefChip(mb, event.ref_name));
      }
      if (event.before_oid && event.after_oid) {
        content.push(
          " from ",
          commitRef({ oid: event.before_oid, mb }),
          " to ",
          commitRef({ oid: event.after_oid, mb }),
        );
      }
      break;
    case "head_ref_deleted":
      content.push("deleted the ");
      if (event.ref_name) {
        content.push(timelineRefChip(mb, event.ref_name), " ");
      }
      content.push("branch");
      break;
    case "base_ref_changed":
      content.push("changed the base branch");
      if (event.previous_ref_name && event.current_ref_name) {
        content.push(
          " from ",
          timelineRefChip(mb, event.previous_ref_name),
          " to ",
          timelineRefChip(mb, event.current_ref_name),
        );
      }
      break;
    case "review_requested":
    case "review_request_removed": {
      const target = event.requested_reviewer
        ? authorLabel(mb, event.requested_reviewer, event.requested_reviewer_avatar_url ?? null)
        : event.requested_team
          ? h("span", { class: "github-team-mention" }, [`@${event.requested_team}`])
          : "a reviewer";
      content.push(
        kind === "review_requested" ? "requested a review from " : "removed review request for ",
        target,
      );
      break;
    }
    case "review_dismissed":
      content.push("dismissed a stale review");
      if (event.dismissal_message) {
        content.push(`: ${event.dismissal_message}`);
      }
      break;
    case "cross_referenced": {
      const mention = renderSourceEntityMention(event, deps);
      content.push(
        "mentioned this in ",
        mention ?? (event.source_kind === "pull" ? "a pull request" : "an issue"),
      );
      break;
    }
    case "referenced": {
      const oid =
        typeof event.commit_oid === "string" && /^[a-f0-9]{40}$/.test(event.commit_oid)
          ? event.commit_oid
          : "";
      const sameRepo =
        !event.commit_repository ||
        (typeof deps.sameRepo === "string" &&
          event.commit_repository.toLowerCase() === deps.sameRepo.toLowerCase());
      const isInternal = Boolean(sameRepo && oid);
      const href = isInternal ? `/commit/${oid}` : (event.commit_url ?? null);
      content.push(
        "referenced this in commit ",
        oid
          ? commitRef({ oid, href, external: !isInternal, onOpen: deps.onOpenRoute, mb })
          : "a commit",
      );
      if (event.commit_message) {
        content.push(
          " ",
          h("span", { class: "github-pull-commit-subject" }, mb.titleNodes(event.commit_message)),
        );
      }
      break;
    }
    case "connected":
    case "disconnected": {
      const mention = renderSourceEntityMention(event, deps);
      const fallback = event.source_kind === "issue" ? "an issue" : "a pull request";
      content.push(kind === "connected" ? "linked " : "unlinked ", mention ?? fallback);
      break;
    }
    case "issue_type_added":
    case "issue_type_changed":
    case "issue_type_removed": {
      const label = event.issue_type_name ?? "issue type";
      if (kind === "issue_type_changed" && event.prev_issue_type_name) {
        content.push(
          "changed the type from ",
          h("span", { class: "github-issue-type-pill" }, [event.prev_issue_type_name]),
          " to ",
          h("span", { class: "github-issue-type-pill" }, [label]),
        );
      } else {
        content.push(
          kind === "issue_type_added" ? "set the type to " : "removed the type ",
          h("span", { class: "github-issue-type-pill" }, [label]),
        );
      }
      break;
    }
    case "sub_issue_added":
    case "sub_issue_removed":
    case "parent_issue_added":
    case "parent_issue_removed": {
      const subjNum = isPositiveEntityNumber(event.subject_number) ? event.subject_number : 0;
      const phrase =
        kind === "sub_issue_added"
          ? "added sub-issue "
          : kind === "sub_issue_removed"
            ? "removed sub-issue "
            : kind === "parent_issue_added"
              ? "added parent issue "
              : "removed parent issue ";
      const crossRepo = crossRepoFromUrl(event.subject_url, deps.sameRepo);
      const external = crossRepo !== null;
      const href = external
        ? (event.subject_url ?? null)
        : subjNum > 0
          ? `/issue/${subjNum}`
          : null;
      content.push(
        phrase,
        subjNum > 0
          ? entityMention({
              kind: "issue",
              state: issueMentionState(event.subject_state, event.subject_state_reason),
              state_reason: event.subject_state_reason ?? null,
              title: event.subject_title ?? "",
              number: subjNum,
              href,
              external,
              repository: crossRepo,
              onOpen: deps.onOpenRoute,
              mb,
            })
          : "an issue",
      );
      break;
    }
    default:
      return null;
  }

  if (when) {
    content.push(" ", when);
  }
  return h(
    "div",
    {
      class: `github-pull-event github-timeline-event github-timeline-event-${kind}`,
      "data-timeline-kind": kind,
      ...(event.state_reason ? { "data-state-reason": event.state_reason } : {}),
      ...(event.id ? { "data-timeline-id": event.id } : {}),
    },
    content,
  );
}

/**
 * Extract GitHub ````suggestion` fenced blocks from a review comment body in O(N) time
 * with a single-pass line scanner so unclosed fences cannot cause regex backtracking.
 *
 * @param {string} markdown
 * @returns {string[]}
 */
export function extractSuggestionBlocks(markdown) {
  if (typeof markdown !== "string" || !markdown.includes("```")) {
    return [];
  }
  /** @type {string[]} */
  const blocks = [];
  const lines = markdown.split(/\r?\n/);
  let openFenceLen = 0;
  /** @type {string[]} */
  let current = [];
  for (const line of lines) {
    if (openFenceLen === 0) {
      const openMatch = /^ {0,3}(`{3,})suggestion[ \t]*$/.exec(line);
      if (openMatch !== null) {
        openFenceLen = openMatch[1].length;
        current = [];
      }
    } else {
      const closeMatch = /^ {0,3}(`{3,})[ \t]*$/.exec(line);
      if (closeMatch !== null && closeMatch[1].length >= openFenceLen) {
        blocks.push(current.join("\n"));
        openFenceLen = 0;
        current = [];
      } else {
        current.push(line);
      }
    }
  }
  return blocks;
}

/**
 * Render a GitHub `Suggested change` diff preview box for one suggestion block.
 *
 * @param {string} suggestedText
 * @param {string | null} [originalTailLine]
 * @returns {HTMLElement}
 */
export function renderSuggestionPreview(suggestedText, originalTailLine = null) {
  const lines = suggestedText.split("\n");
  /** @type {HTMLElement[]} */
  const rows = [];
  if (originalTailLine !== null) {
    rows.push(
      h("span", { class: "github-pull-hunk-line", "data-kind": "del" }, [
        `-${originalTailLine.replace(/^[ +-]/, "")}`,
      ]),
    );
  }
  for (const line of lines) {
    rows.push(h("span", { class: "github-pull-hunk-line", "data-kind": "add" }, [`+${line}`]));
  }
  return h("div", { class: "github-suggestion-box" }, [
    h("div", { class: "github-suggestion-head" }, ["Suggested change"]),
    h("pre", { class: "github-pull-hunk github-suggestion-diff" }, rows),
  ]);
}

/**
 * Scroll smoothly to and briefly highlight a comment anchor if `window.location.hash`
 * matches `#conversation`, `#issuecomment-<id>`, `#pullrequestreview-<id>`, or
 * `#discussion_r<id>`.
 *
 * @param {HTMLElement} root
 * @param {MetabrowserPublicSdk} mb
 * @param {AbortSignal} [signal]
 * @returns {boolean} True if an anchor element was found and focused/scrolled.
 */
export function scrollToCommentFragment(root, mb, signal) {
  const rawHash = typeof window !== "undefined" ? window.location.hash : "";
  if (rawHash === "#conversation") {
    const firstComment =
      root.querySelector(
        '[id^="issuecomment-"], [id^="pullrequestreview-"], [id^="discussion_r"]',
      ) ??
      root.querySelectorAll(".github-pull-card")[1] ??
      root.firstElementChild;
    if (!(firstComment instanceof HTMLElement)) {
      return false;
    }
    firstComment.scrollIntoView?.({ behavior: "smooth", block: "start" });
    return true;
  }
  if (!/^#(?:issuecomment-[0-9]+|pullrequestreview-[0-9]+|discussion_r[0-9]+)$/.test(rawHash)) {
    return false;
  }
  const targetId = rawHash.slice(1);
  const target = root.querySelector(`#${targetId}`);
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  for (let node = target.parentElement; node !== null; node = node.parentElement) {
    if (node.tagName === "DETAILS") {
      /** @type {HTMLDetailsElement} */ (node).open = true;
    }
  }
  target.scrollIntoView?.({ block: "nearest" });
  if (typeof mb.highlightChange === "function") {
    mb.highlightChange(target, { signal });
  }
  return true;
}

/**
 * Group PR review comments into root threads (oldest root first) paired with resolved/outdated
 * metadata from `UnifiedTimelineProjection.reviewThreads`.
 *
 * @template {{id: number | string, timeline_id?: string | number | null, path: string, line: number | null, outdated: boolean, reply: boolean, at: string, inReplyTo?: number | string | null}} T
 * @param {ReadonlyArray<T>} comments
 * @param {ReadonlyArray<ReviewThreadInfo>} [threadStates]
 * @returns {Array<{root: T, replies: T[], resolved: boolean, resolvedBy: string | null, outdated: boolean}>}
 */
export function groupReviewThreads(comments, threadStates = []) {
  /** @type {Map<string, ReviewThreadInfo>} */
  const stateByRoot = new Map();
  for (const st of threadStates) {
    if (st && isNumericDatabaseId(st.root_comment_id)) {
      stateByRoot.set(String(st.root_comment_id), st);
    }
  }
  /** @type {Array<{root: T, replies: T[], resolved: boolean, resolvedBy: string | null, outdated: boolean}>} */
  const threads = [];
  /** @type {Map<string, {root: T, replies: T[], resolved: boolean, resolvedBy: string | null, outdated: boolean}>} */
  const byRootId = new Map();
  /** @type {{root: T, replies: T[], resolved: boolean, resolvedBy: string | null, outdated: boolean} | null} */
  let current = null;
  for (const comment of comments) {
    const rootKey = String(comment.timeline_id ?? comment.id);
    const idKey = String(comment.id);
    if (!comment.reply || current === null) {
      const st = stateByRoot.get(rootKey) ?? stateByRoot.get(idKey);
      const entry = {
        root: comment,
        replies: [],
        resolved: st?.is_resolved === true,
        resolvedBy: st?.resolved_by ?? null,
        outdated: st?.is_outdated === true || comment.outdated === true,
      };
      threads.push(entry);
      byRootId.set(idKey, entry);
      if (rootKey !== idKey) {
        byRootId.set(rootKey, entry);
      }
      current = entry;
    } else {
      const parent =
        comment.inReplyTo !== undefined && comment.inReplyTo !== null
          ? byRootId.get(String(comment.inReplyTo))
          : undefined;
      (parent ?? current).replies.push(comment);
    }
  }
  return threads;
}

/**
 * Wrap a resolved PR review thread in a collapsed native `<details>` disclosure with
 * `.fold-expander.disclosure-toggle` so resolved noise stays out of the way while staying
 * one click away.
 *
 * @param {{
 *   path: string,
 *   resolvedBy: string | null,
 *   replyCount: number,
 *   bodyNode: HTMLElement,
 *   mb: MetabrowserPublicSdk,
 * }} options
 * @returns {HTMLElement}
 */
export function wrapResolvedThread(options) {
  const who = options.resolvedBy ? ` by ${options.resolvedBy}` : "";
  const count = options.replyCount + 1;
  const label = `${options.path} · Resolved${who} (${options.mb.formatInteger(count)} ${count === 1 ? "comment" : "comments"})`;
  return h("details", { class: "github-resolved-thread" }, [
    h("summary", { class: "fold-expander disclosure-toggle github-resolved-thread-summary" }, [
      h("span", {}, [label]),
    ]),
    options.bodyNode,
  ]);
}

/**
 * Check if a comment's external URL is safe and render a fallback external link helper.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string | null | undefined} href
 * @param {string} label
 * @returns {HTMLElement | null}
 */
export function externalCommentLink(mb, href, label) {
  if (!href) {
    return null;
  }
  return outside(mb, href, "", [label], "github-pull-external-action");
}
